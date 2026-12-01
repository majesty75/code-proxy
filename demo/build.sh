#!/bin/sh
set -eu
cd "$(dirname "$0")/lk"
case "$(uname -s)" in
    Darwin)
        nm_tool=$(xcrun --find llvm-nm)
        linker="$PWD/../bin/ld.lld"
        ;;
    Linux)
        nm_tool=$(command -v llvm-nm)
        linker=$(command -v ld.lld)
        ;;
    *) echo "Use WSL 2 on Windows to build this demo." >&2; exit 1 ;;
esac
make -j6 PROJECT=qemu-virt-arm64-test TOOLCHAIN=clang LK_LD="$linker" LK_NM="$nm_tool" LK_SIZE=true LIBGCC= build-qemu-virt-arm64-test/lk.elf compdb
