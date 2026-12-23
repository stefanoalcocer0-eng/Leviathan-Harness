#!/bin/sh
cd "$(dirname "$0")" || exit 1
exec sh start.sh serve deepseek --target capture
