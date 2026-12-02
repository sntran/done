// Diagnostic of real Rust startup and libc calls, not the Deno runtime.
use std::sync::atomic::{AtomicI32, Ordering};
#[cfg(feature = "runtime")]
mod linux;
static DELIVERED: AtomicI32 = AtomicI32::new(0);
extern "C" fn handler(signal: libc::c_int) {
    DELIVERED.store(signal, Ordering::Relaxed);
}

#[repr(C)]
struct Guarded<T> {
    value: T,
    guard: [u8; 16],
}

fn main() {
    let argument = std::env::args().nth(1);
    match argument.as_deref() {
        Some("--unwind") => {
            std::panic::set_hook(Box::new(|_| {}));
            let local = std::panic::catch_unwind(|| panic!("expected local panic"));
            let thread = std::thread::spawn(|| panic!("expected worker panic")).join();
            let passed = local.is_err() && thread.is_err();
            println!("{{\"kind\":\"rust-entry-probe\",\"unwind\":{passed}}}");
            if !passed { std::process::exit(1); }
        }
        #[cfg(feature = "runtime")]
        Some(argument) if argument.starts_with("--platform-") => {
            linux::run(&argument[11..]);
            println!("{{\"kind\":\"rust-entry-probe\",\"platform\":true}}");
        }
        Some("--thread") => {
            let answer = std::thread::spawn(|| 6 * 7).join().unwrap();
            println!("{{\"kind\":\"rust-entry-probe\",\"thread\":{answer}}}");
        }
        Some("--signal") => unsafe {
            // No signal is raised: a round-trip of SA_RESTART alone exposes
            // the layout mismatch without depending on timing or a crash.
            let mut action: libc::sigaction = core::mem::zeroed();
            let mut actual: libc::sigaction = core::mem::zeroed();
            action.sa_sigaction = handler as *const () as libc::sighandler_t;
            action.sa_flags = libc::SA_RESTART;
            let set = libc::sigaction(libc::SIGUSR1, &action, core::ptr::null_mut());
            let get = libc::sigaction(libc::SIGUSR1, core::ptr::null(), &mut actual);
            let passed = set == 0 && get == 0 && actual.sa_flags & libc::SA_RESTART != 0;
            println!("{{\"kind\":\"rust-entry-probe\",\"signal\":{passed},\"set\":{set},\"get\":{get},\"expected_flag\":{},\"actual_flags\":{}}}",
                     libc::SA_RESTART, actual.sa_flags);
            if !passed {
                std::process::exit(1);
            }
        },
        Some("--signal-delivery") => unsafe {
            let mut original: libc::sigaction = core::mem::zeroed();
            let mut action: libc::sigaction = core::mem::zeroed();
            action.sa_sigaction = handler as *const () as libc::sighandler_t;
            action.sa_flags = libc::SA_RESTART;
            let set = libc::sigaction(libc::SIGUSR1, &action, &mut original);
            let raised = libc::raise(libc::SIGUSR1);
            let restore = libc::sigaction(libc::SIGUSR1, &original, core::ptr::null_mut());
            let passed = set == 0 && raised == 0 && restore == 0 &&
                DELIVERED.load(Ordering::Relaxed) == libc::SIGUSR1;
            println!("{{\"kind\":\"rust-entry-probe\",\"delivery\":{passed}}}");
            if !passed { std::process::exit(1); }
        },
        Some("--signal-mask") => unsafe {
            let mut mask: libc::sigset_t = core::mem::zeroed();
            // Native sigemptyset writes only eight bytes; the Rust structure
            // must be fully initialized, including its upper 120 bytes.
            core::ptr::write_bytes(&mut mask, 0xff, 1);
            let empty = libc::sigemptyset(&mut mask);
            let bytes = core::slice::from_raw_parts((&mask as *const libc::sigset_t).cast::<u8>(),
                core::mem::size_of_val(&mask));
            let cleared = bytes.iter().all(|&x| x == 0);
            let add = libc::sigaddset(&mut mask, libc::SIGUSR1);
            let member = libc::sigismember(&mask, libc::SIGUSR1);
            let mut old: libc::sigset_t = core::mem::zeroed();
            let block = libc::pthread_sigmask(libc::SIG_BLOCK, &mask, &mut old);
            let mut actual: libc::sigset_t = core::mem::zeroed();
            let query = libc::pthread_sigmask(libc::SIG_SETMASK, core::ptr::null(), &mut actual);
            let blocked = libc::sigismember(&actual, libc::SIGUSR1);
            let restore = libc::pthread_sigmask(libc::SIG_SETMASK, &old, core::ptr::null_mut());
            let passed = empty == 0 && cleared && add == 0 && member == 1 &&
                block == 0 && query == 0 && blocked == 1 && restore == 0;
            println!("{{\"kind\":\"rust-entry-probe\",\"mask\":{passed}}}");
            if !passed { std::process::exit(1); }
        },
        Some("--pthread") => unsafe {
            let mut attr = Guarded { value: core::mem::zeroed::<libc::pthread_attr_t>(), guard: [0xa5; 16] };
            let init = libc::pthread_attr_init(&mut attr.value);
            let guards_intact = attr.guard == [0xa5; 16];
            let set = libc::pthread_attr_setstacksize(&mut attr.value, 2 * 1024 * 1024);
            let mut stack_size = 0;
            let get = libc::pthread_attr_getstacksize(&attr.value, &mut stack_size);
            let destroy = libc::pthread_attr_destroy(&mut attr.value);
            let passed = init == 0 && guards_intact && set == 0 && get == 0 &&
                stack_size == 2 * 1024 * 1024 && destroy == 0 && attr.guard == [0xa5; 16];
            println!("{{\"kind\":\"rust-entry-probe\",\"attributes\":{passed}}}");
            if !passed { std::process::exit(1); }
        },
        None => println!("{{\"kind\":\"rust-entry-probe\",\"answer\":42}}"),
        _ => std::process::exit(2),
    }
}
