#!/bin/sh

export PYTHONPATH="./src:$PYTHONPATH"

exec "$@"
