#![allow(dead_code, non_snake_case, unused_imports)]
use std::ffi::c_void;
use std::marker::PhantomData;
use std::ptr;
use std::sync::{Mutex, OnceLock};
use std::thread::ThreadId;

struct Allocator;
mod array_buffer { pub(crate) use super::Allocator; }
struct RealIsolate;
struct JSRuntime;
#[derive(Clone, Copy)]
struct JSValue(usize);
fn jsv_undefined() -> JSValue { JSValue(0) }
fn jsv_is_undefined(value: &JSValue) -> bool { value.0 == 0 }
struct SharedPtrBase<T>(PhantomData<T>);
impl<T> Default for SharedPtrBase<T> {
    fn default() -> Self { Self(PhantomData) }
}
type BackingStoreDeleterCallback = unsafe extern "C" fn(*mut c_void, usize, *mut c_void);
struct Iso { rt: *mut JSRuntime, pending_array_buffer_frees: Vec<(*mut Allocator, *mut c_void, usize)> }
thread_local! { static CURRENT_ISO: std::cell::Cell<usize> = const { std::cell::Cell::new(0) }; }
fn current_iso() -> *mut RealIsolate { CURRENT_ISO.with(|p| p.get() as *mut RealIsolate) }
fn iso_state(p: *mut RealIsolate) -> &'static mut Iso { unsafe { &mut *(p as *mut Iso) } }
mod allocator {
    use super::*;
    pub fn allocator_shared_get(_: &SharedPtrBase<Allocator>) -> *mut Allocator { ptr::null_mut() }
    pub fn allocator_is_rust(_: *mut Allocator) -> bool { false }
    pub unsafe fn allocator_free(_: *mut Allocator, _: *mut c_void, _: usize) { panic!("unexpected allocator call") }
}
unsafe extern "C" {
    fn malloc(size: usize) -> *mut c_void;
    fn calloc(count: usize, size: usize) -> *mut c_void;
    fn free(pointer: *mut c_void);
}
fn releases() -> &'static Mutex<Vec<(usize, usize, ThreadId)>> {
    static RELEASES: OnceLock<Mutex<Vec<(usize, usize, ThreadId)>>> = OnceLock::new();
    RELEASES.get_or_init(|| Mutex::new(Vec::new()))
}
unsafe fn JS_FreeValueRT(runtime: *mut JSRuntime, value: JSValue) {
    releases().lock().unwrap().push((runtime as usize, value.0, std::thread::current().id()));
}
mod subject {
    use super::*;
    use std::collections::{HashMap, HashSet};
    use std::sync::atomic::{AtomicUsize, Ordering};
    unsafe extern "C" fn noop_deleter(_: *mut c_void, _: usize, _: *mut c_void) {}
    include!(concat!(env!("OUT_DIR"), "/arraybuffer-production.rs"));

    #[cfg(test)]
    mod tests {
        use super::*;
        unsafe extern "C" fn record_drop(data: *mut c_void, _: usize, tag: *mut c_void) {
            releases().lock().unwrap().push((tag as usize, 999, std::thread::current().id()));
            unsafe { free(data); }
        }
        unsafe fn make_store(runtime: usize, value: usize) -> (*mut BsInner, *mut c_void) {
            let data = unsafe { malloc(4) };
            assert!(!data.is_null());
            unsafe { ptr::copy_nonoverlapping([1u8, 2, 3, 4].as_ptr(), data as *mut u8, 4); }
            let store = BsInner::boxed(data, 4, false, noop_deleter, ptr::null_mut(), false);
            let mut reg = backing_registry().lock().unwrap();
            unsafe { (*store).runtime = runtime as *mut JSRuntime; (*store).retained_val = JSValue(value); }
            registry_add(&mut reg, data as usize, store);
            (store, data)
        }
        fn drop_on_thread(address: usize) -> std::thread::JoinHandle<()> {
            std::thread::spawn(move || unsafe {
                let store = address as *mut BsInner;
                assert_eq!((*store).refcount.fetch_sub(1, Ordering::SeqCst), 1);
                BsInner::destroy(store);
            })
        }
        fn records(runtime: usize) -> Vec<(usize, usize, ThreadId)> {
            releases().lock().unwrap().iter().filter(|r| r.0 == runtime).copied().collect()
        }
        #[test]
        fn null_data_does_not_alias_unrelated_runtime_buffers() {
            let first = BsInner::new_allocated(0, false);
            let second = BsInner::new_allocated(0, false);
            {
                let mut reg = backing_registry().lock().unwrap();
                unsafe {
                    (*first).runtime = 0x601 as *mut JSRuntime;
                    (*first).retained_val = JSValue(1);
                    (*second).runtime = 0x602 as *mut JSRuntime;
                    (*second).retained_val = JSValue(2);
                }
                registry_add(&mut reg, 0, first);
                registry_add(&mut reg, 0, second);
                assert!(!reg.aliases.contains_key(&0));
                assert!(aliases_for_runtime(&reg, 0, 0x601 as *mut JSRuntime).is_empty());
            }
            drop_on_thread(first as usize).join().unwrap();
            drop_on_thread(second as usize).join().unwrap();
            drain_deferred_backing_stores(0x601 as *mut JSRuntime);
            assert_eq!(records(0x601).len(), 1);
            assert!(records(0x602).is_empty());
            drain_deferred_backing_stores(0x602 as *mut JSRuntime);
            assert_eq!(records(0x602).len(), 1);
        }
        #[test]
        fn nonnull_detachment_is_scoped_to_the_owning_runtime() {
            let (first, data1) = unsafe { make_store(0x701, 1) };
            let (second, data2) = unsafe { make_store(0x702, 2) };
            {
                let mut reg = backing_registry().lock().unwrap();
                // Model an externally shared pointer present in two runtimes.
                registry_add(&mut reg, data1 as usize, second);
                assert_eq!(aliases_for_runtime(&reg, data1 as usize, 0x701 as *mut JSRuntime), vec![first as usize]);
                assert_eq!(aliases_for_runtime(&reg, data1 as usize, 0x702 as *mut JSRuntime), vec![second as usize]);
                registry_remove(&mut reg, data1 as usize, second);
            }
            drop_on_thread(first as usize).join().unwrap();
            drop_on_thread(second as usize).join().unwrap();
            drain_deferred_backing_stores(0x701 as *mut JSRuntime);
            drain_deferred_backing_stores(0x702 as *mut JSRuntime);
            unsafe { free(data1); free(data2); }
        }
        #[test]
        fn active_owner_thread_releases_without_accumulating_a_queue() {
            let runtime = 0x501;
            let mut isolate = Box::new(Iso { rt: runtime as *mut JSRuntime, pending_array_buffer_frees: Vec::new() });
            let (store, data) = unsafe { make_store(runtime, 66) };
            CURRENT_ISO.with(|p| p.set((&mut *isolate as *mut Iso) as usize));
            unsafe { (*store).refcount.store(0, Ordering::SeqCst); BsInner::destroy(store); }
            CURRENT_ISO.with(|p| p.set(0));
            assert_eq!(records(runtime), vec![(runtime, 66, std::thread::current().id())]);
            assert!(!backing_registry().lock().unwrap().pending.contains_key(&runtime));
            unsafe { free(data); }
        }
        #[test]
        fn foreign_thread_drop_waits_for_owner_checkpoint() {
            let runtime = 0x101;
            let owner = std::thread::current().id();
            let (store, data) = unsafe { make_store(runtime, 77) };
            drop_on_thread(store as usize).join().unwrap();
            assert!(records(runtime).is_empty());
            drain_deferred_backing_stores(runtime as *mut JSRuntime);
            assert_eq!(records(runtime), vec![(runtime, 77, owner)]);
            unsafe { free(data); }
        }
        #[test]
        fn runtime_queues_are_independent() {
            let (first, data1) = unsafe { make_store(0x201, 1) };
            let (second, data2) = unsafe { make_store(0x202, 2) };
            drop_on_thread(first as usize).join().unwrap();
            drop_on_thread(second as usize).join().unwrap();
            drain_deferred_backing_stores(0x201 as *mut JSRuntime);
            assert_eq!(records(0x201).len(), 1);
            assert!(records(0x202).is_empty());
            drain_deferred_backing_stores(0x202 as *mut JSRuntime);
            assert_eq!(records(0x202).len(), 1);
            unsafe { free(data1); free(data2); }
        }
        #[test]
        fn live_store_survives_runtime_teardown_without_context_access() {
            let runtime = 0x301;
            let (store, data) = unsafe { make_store(runtime, 88) };
            unsafe { (*store).allocator_isolate = 1 as *mut RealIsolate; }
            unsafe { release_backing_stores_for_runtime(runtime as *mut JSRuntime); }
            unsafe {
                assert!((*store).runtime.is_null());
                assert!((*store).allocator_isolate.is_null());
                assert!(jsv_is_undefined(&(*store).retained_val));
                assert_ne!((*store).data, data);
                assert_eq!(std::slice::from_raw_parts((*store).data as *const u8, 4), &[1, 2, 3, 4]);
            }
            drop_on_thread(store as usize).join().unwrap();
            assert_eq!(records(runtime).len(), 1);
            unsafe { free(data); }
        }
        #[test]
        fn last_drop_and_runtime_teardown_share_one_ownership_boundary() {
            for index in 0..64 {
                let runtime = 0x1000 + index;
                let owner = std::thread::current().id();
                let (store, data) = unsafe { make_store(runtime, index + 1) };
                let dropper = drop_on_thread(store as usize);
                unsafe { release_backing_stores_for_runtime(runtime as *mut JSRuntime); }
                dropper.join().unwrap();
                drain_deferred_backing_stores(runtime as *mut JSRuntime);
                assert_eq!(records(runtime), vec![(runtime, index + 1, owner)]);
                unsafe { free(data); }
            }
        }
        #[test]
        fn isolate_callbacks_are_deferred_even_without_a_retained_js_value() {
            let runtime = 0x401;
            let data = unsafe { malloc(4) };
            let store = BsInner::boxed(data, 4, false, record_drop, runtime as *mut c_void, false);
            { let _reg = backing_registry().lock().unwrap(); unsafe { (*store).runtime = runtime as *mut JSRuntime; } }
            drop_on_thread(store as usize).join().unwrap();
            assert!(records(runtime).is_empty());
            drain_deferred_backing_stores(runtime as *mut JSRuntime);
            assert_eq!(records(runtime), vec![(runtime, 999, std::thread::current().id())]);
        }
    }
}
