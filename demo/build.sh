#!/bin/sh
set -eu
cd "$(dirname "$0")/lk"
make -j6 PROJECT=qemu-virt-arm64-test TOOLCHAIN=clang LK_LD="$PWD/../bin/ld.lld" LK_NM=/Library/Developer/CommandLineTools/usr/bin/llvm-nm LK_SIZE=true LIBGCC= build-qemu-virt-arm64-test/lk.elf compdb
