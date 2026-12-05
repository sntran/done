// Diagnostic of real Rust startup and libc calls, not the Deno runtime.
use std::sync::atomic::{AtomicI32, Ordering};
#[cfg(feature = "runtime")]
mod linux;
mod tls;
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
        Some("--error-string") => {
            let error = std::io::Error::from_raw_os_error(2).to_string();
            assert!(!error.is_empty());
            assert!(error.contains("os error 2"));
            println!("{{\"kind\":\"rust-entry-probe\",\"error_string\":true}}");
        },
        Some("--tls") => tls::run(),
        Some("--random") => unsafe {
            let mut bytes = [0xa5u8; 514];
            let direct = libc::getrandom(bytes.as_mut_ptr().add(1).cast(), 512, 0);
            let syscall = libc::syscall(libc::SYS_getrandom, bytes.as_mut_ptr().add(1), 512usize, 4u32);
            let mut map = std::collections::HashMap::new();
            map.insert("answer", 42);
            let passed = direct == 512 && syscall == 512 && bytes[0] == 0xa5 && bytes[513] == 0xa5 &&
                bytes[1..513].iter().any(|&x| x != 0xa5) && map["answer"] == 42;
            println!("{{\"kind\":\"rust-entry-probe\",\"random\":{passed}}}");
            if !passed { std::process::exit(1); }
        },
        Some("--exec-path") => {
            let executable = std::env::current_exe().unwrap();
            let mut bytes = [0xa5u8; 5];
            let length = unsafe { libc::readlink(c"/proc/self/exe".as_ptr(), bytes.as_mut_ptr().cast(), 3) };
            assert_eq!(length, 3);
            assert_eq!(&bytes[..3], &executable.as_os_str().as_encoded_bytes()[..3]);
            assert_eq!(&bytes[3..], &[0xa5, 0xa5]);
            println!("{{\"kind\":\"rust-entry-probe\",\"executable\":\"{}\"}}", executable.display());
        }
        #[cfg(feature = "runtime")]
        Some("--self-child") => {
            println!("self-child:{}", std::env::args().nth(2).unwrap());
            std::process::exit(23);
        }
        #[cfg(feature = "runtime")]
        Some("--self-noexec") => {
            use std::os::unix::fs::PermissionsExt;
            let executable = std::env::current_exe().unwrap();
            let permissions = std::fs::metadata(&executable).unwrap().permissions();
            std::fs::set_permissions(&executable, std::fs::Permissions::from_mode(0o644)).unwrap();
            let result = std::process::Command::new(&executable).arg("--self-child").output();
            std::fs::set_permissions(&executable, permissions).unwrap();
            assert_eq!(result.unwrap_err().kind(), std::io::ErrorKind::PermissionDenied);
            println!("execute-denied");
        }
        #[cfg(feature = "runtime")]
        Some("--self-spawn") => {
            use std::os::unix::process::CommandExt;
            let executable = std::env::current_exe().unwrap();
            for force_fork in [false, true] {
                let mut command = std::process::Command::new(&executable);
                command.args(["--self-child", "two words"]);
                if force_fork {
                    unsafe { command.pre_exec(|| Ok(())); }
                }
                let result = command.output().unwrap();
                assert_eq!(result.status.code(), Some(23), "{}", String::from_utf8_lossy(&result.stderr));
                assert_eq!(result.stdout, b"self-child:two words\n");
            }
            let copy = std::env::temp_dir().join(format!("done-com-exec-{}.com", std::process::id()));
            std::fs::copy(&executable, &copy).unwrap();
            let result = std::process::Command::new(&copy).arg("--self-noexec").output().unwrap();
            std::fs::remove_file(copy).unwrap();
            assert!(result.status.success(), "{}", String::from_utf8_lossy(&result.stderr));
            assert_eq!(result.stdout, b"execute-denied\n");
            println!("{{\"kind\":\"rust-entry-probe\",\"self_spawn\":true}}");
        }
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
