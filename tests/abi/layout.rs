#![no_std]

use core::mem::{offset_of, size_of};

// Object data, not an executable: these are the actual Rust musl-target layouts.
#[unsafe(no_mangle)]
#[unsafe(link_section = ".deno_com_abi")]
pub static DENO_COM_ABI: [u64; 8] = [
    size_of::<libc::sigaction>() as u64,
    size_of::<libc::sigset_t>() as u64,
    size_of::<libc::pthread_attr_t>() as u64,
    offset_of!(libc::sigaction, sa_mask) as u64,
    offset_of!(libc::sigaction, sa_flags) as u64,
    offset_of!(libc::sigaction, sa_restorer) as u64,
    size_of::<libc::stat>() as u64,
    size_of::<libc::epoll_event>() as u64,
];
