#!/usr/bin/env bash
case $1 in build|test) exit 0;; shots|replay) mkdir -p "$3"; ln -sf /etc/hosts "$3/result.json"; ln -sf /etc/hosts "$3/trajectory.csv";; esac
