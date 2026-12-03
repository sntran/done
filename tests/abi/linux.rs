//! Real kernel behavior behind the Linux bring-up boundary.
use std::ffi::CString;
use std::os::fd::AsRawFd;
use std::sync::{Arc, Barrier, Mutex};

pub fn run(case: &str) {
    match case {
        "reactor" => reactor(),
        "watch" => watch(),
        "udp" => udp(),
        "xattr" => xattr(),
        "wait" => wait(),
        "contention" => contention(),
        "command" => command(),
        _ => panic!("unknown platform case: {case}"),
    }
}

fn reactor() { unsafe {
    let epoll = libc::epoll_create1(libc::EPOLL_CLOEXEC);
    let wake = libc::eventfd(0, libc::EFD_NONBLOCK | libc::EFD_CLOEXEC);
    assert!(epoll >= 0 && wake >= 0);
    let mut interest = libc::epoll_event { events: (libc::EPOLLIN | libc::EPOLLET) as u32, u64: 0xd00d };
    assert_eq!(libc::epoll_ctl(epoll, libc::EPOLL_CTL_ADD, wake, &mut interest), 0);
    let mut event: libc::epoll_event = std::mem::zeroed();
    assert_eq!(libc::epoll_wait(epoll, &mut event, 1, 0), 0);
    let writer = std::thread::spawn(move || {
        std::thread::sleep(std::time::Duration::from_millis(10));
        let value: u64 = 3;
        assert_eq!(libc::write(wake, (&value as *const u64).cast(), 8), 8);
    });
    assert_eq!(libc::epoll_wait(epoll, &mut event, 1, 1000), 1);
    let token = event.u64;
    assert_eq!(token, 0xd00d);
    let mut value: u64 = 0;
    assert_eq!(libc::read(wake, (&mut value as *mut u64).cast(), 8), 8);
    assert_eq!(value, 3);
    assert_eq!(libc::epoll_wait(epoll, &mut event, 1, 0), 0);
    writer.join().unwrap();
    assert_eq!(libc::epoll_ctl(epoll, libc::EPOLL_CTL_DEL, wake, std::ptr::null_mut()), 0);
    assert_eq!(libc::close(wake), 0);
    assert_eq!(libc::close(epoll), 0);
} }

fn directory(case: &str) -> std::path::PathBuf {
    let path = std::env::temp_dir().join(format!("done-com-{case}-{}", std::process::id()));
    std::fs::create_dir(&path).unwrap();
    path
}

fn watch() { unsafe {
    let path = directory("watch");
    let name = CString::new(path.as_os_str().as_encoded_bytes()).unwrap();
    let fd = libc::inotify_init1(libc::IN_CLOEXEC | libc::IN_NONBLOCK);
    assert!(fd >= 0);
    let watch = libc::inotify_add_watch(fd, name.as_ptr(), libc::IN_CREATE);
    assert!(watch >= 0);
    std::fs::write(path.join("created"), b"event").unwrap();
    let mut poll = libc::pollfd { fd, events: libc::POLLIN, revents: 0 };
    assert_eq!(libc::poll(&mut poll, 1, 1000), 1);
    let mut bytes = [0u8; 1024];
    let count = libc::read(fd, bytes.as_mut_ptr().cast(), bytes.len());
    assert!(count >= 16);
    assert_eq!(i32::from_ne_bytes(bytes[..4].try_into().unwrap()), watch);
    assert_ne!(u32::from_ne_bytes(bytes[4..8].try_into().unwrap()) & libc::IN_CREATE, 0);
    assert_eq!(libc::inotify_rm_watch(fd, watch), 0);
    assert_eq!(libc::close(fd), 0);
    std::fs::remove_dir_all(path).unwrap();
} }

fn udp() { unsafe {
    let receive = std::net::UdpSocket::bind("127.0.0.1:0").unwrap();
    let sender = std::net::UdpSocket::bind("127.0.0.1:0").unwrap();
    sender.send_to(b"one", receive.local_addr().unwrap()).unwrap();
    sender.send_to(b"two", receive.local_addr().unwrap()).unwrap();
    let mut buffers = [[0u8; 16]; 2];
    let mut vectors = [
        libc::iovec { iov_base: buffers[0].as_mut_ptr().cast(), iov_len: 16 },
        libc::iovec { iov_base: buffers[1].as_mut_ptr().cast(), iov_len: 16 },
    ];
    let mut messages: [libc::mmsghdr; 2] = std::mem::zeroed();
    for i in 0..2 {
        messages[i].msg_hdr.msg_iov = &mut vectors[i];
        messages[i].msg_hdr.msg_iovlen = 1;
    }
    assert_eq!(libc::recvmmsg(receive.as_raw_fd(), messages.as_mut_ptr(), 2,
        libc::MSG_DONTWAIT as u32, std::ptr::null_mut()), 2);
    assert_eq!(&buffers[0][..3], b"one");
    assert_eq!(&buffers[1][..3], b"two");
    assert_eq!(libc::if_nametoindex(c"lo".as_ptr()), 1);
    assert_eq!(libc::if_nametoindex(c"deno_missing0".as_ptr()), 0);
} }

fn xattr() { unsafe {
    let path = directory("xattr");
    let file = path.join("attribute");
    std::fs::write(&file, b"data").unwrap();
    let name = CString::new(file.as_os_str().as_encoded_bytes()).unwrap();
    let key = c"user.done_com_probe";
    assert_eq!(libc::setxattr(name.as_ptr(), key.as_ptr(), b"first".as_ptr().cast(), 5, 1), 0);
    assert_eq!(libc::lsetxattr(name.as_ptr(), key.as_ptr(), b"next".as_ptr().cast(), 4, 2), 0);
    let mut buffer = [0u8; 16];
    assert_eq!(libc::syscall(libc::SYS_getxattr, name.as_ptr(), key.as_ptr(),
        buffer.as_mut_ptr(), buffer.len()), 4);
    assert_eq!(&buffer[..4], b"next");
    std::fs::remove_dir_all(path).unwrap();
} }

fn wait() { unsafe {
    assert_eq!(libc::SIGRTMAX(), 64);
    let child = libc::fork();
    assert!(child >= 0);
    if child == 0 { libc::_exit(23); }
    let mut info: libc::siginfo_t = std::mem::zeroed();
    assert_eq!(libc::waitid(libc::P_PID, child as u32, &mut info, libc::WEXITED), 0);
    assert_eq!(info.si_pid(), child);
    assert_eq!(info.si_status(), 23);
} }

fn contention() {
    let barrier = Arc::new(Barrier::new(8));
    let counter = Arc::new(Mutex::new(0));
    let threads: Vec<_> = (0..8).map(|_| {
        let (barrier, counter) = (barrier.clone(), counter.clone());
        std::thread::spawn(move || {
            barrier.wait();
            for _ in 0..5000 { *counter.lock().unwrap() += 1; }
        })
    }).collect();
    for thread in threads { thread.join().unwrap(); }
    assert_eq!(*counter.lock().unwrap(), 40000);
    let lock = Mutex::new(false);
    let condition = std::sync::Condvar::new();
    let (guard, timeout) = condition.wait_timeout(lock.lock().unwrap(),
        std::time::Duration::from_millis(10)).unwrap();
    assert!(!*guard);
    assert!(timeout.timed_out());
}

fn command() {
    let path = directory("command");
    let output = std::process::Command::new("/bin/sh")
        .args(["-c", "printf '%s' \"$DONE_COM_PROBE\"; exit 23"])
        .env_clear().env("DONE_COM_PROBE", "two words")
        .current_dir(&path).output().unwrap();
    assert_eq!(output.status.code(), Some(23));
    assert_eq!(output.stdout, b"two words");
    assert!(output.stderr.is_empty());
    std::os::unix::fs::symlink("relative-target", path.join("link")).unwrap();
    assert_eq!(std::fs::read_link(path.join("link")).unwrap(), std::path::Path::new("relative-target"));
    std::fs::remove_file(path.join("link")).unwrap();
    std::fs::remove_dir(path).unwrap();
}
