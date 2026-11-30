#!/usr/bin/env bash
case $1 in build|test) exit 0;; shots|replay) mkdir -p "$3"; mkfifo "$3/result.json" "$3/trajectory.csv";; esac
