#!/bin/sh

FILE=/tmp/led-enable

read en < "${FILE}"
echo "${1:-$((! en))}" > "${FILE}"

exit 0

