#!/bin/bash
# run.sh PROGRAMS TEST [ARGUMENT...]: runs a test of build.sh's, which finds its loader from the folder that it is started in.
cd "$1" && exec "./bin/$2" "${@:3}"
