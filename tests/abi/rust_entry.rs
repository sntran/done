// Diagnostic of real Rust startup and libc calls, not the Deno runtime.
extern "C" fn handler(_: libc::c_int) {}

fn main() {
    let argument = std::env::args().nth(1);
    match argument.as_deref() {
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
        None => println!("{{\"kind\":\"rust-entry-probe\",\"answer\":42}}"),
        _ => std::process::exit(2),
    }
}
