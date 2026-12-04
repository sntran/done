// Exercise optimized direct TLS loads/stores, initialization and destruction.
use std::cell::RefCell;
use std::sync::atomic::{AtomicUsize, Ordering};

static DROPS: AtomicUsize = AtomicUsize::new(0);

struct LocalData(Vec<usize>);
impl Drop for LocalData {
    fn drop(&mut self) {
        DROPS.fetch_add(1, Ordering::SeqCst);
    }
}

thread_local! {
    static LOCAL: RefCell<LocalData> = RefCell::new(LocalData(vec![42]));
}

#[inline(never)]
fn read() -> usize {
    LOCAL.with(|local| local.borrow().0[0])
}

#[inline(never)]
fn write(value: usize) {
    LOCAL.with(|local| local.borrow_mut().0[0] = value);
}

pub fn run() {
    assert_eq!(read(), 42);
    write(7);
    let threads: Vec<_> = (0..4).map(|index| std::thread::spawn(move || {
        assert_eq!(read(), 42);
        write(100 + index);
        assert_eq!(read(), 100 + index);
    })).collect();
    for thread in threads {
        thread.join().unwrap();
    }
    assert_eq!(read(), 7);
    assert_eq!(DROPS.load(Ordering::SeqCst), 4);
    println!("{{\"kind\":\"rust-entry-probe\",\"tls\":true}}");
}
