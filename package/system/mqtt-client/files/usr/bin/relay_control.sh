#!/bin/sh

RELAY=/sys/class/gpio/relay/value

read on < "${RELAY}"
echo "${1:-$((! on))}" > "${RELAY}"

exit 0
