#!/bin/bash
# Предметы GPT для заказа audio-to-broll (07.11). usage: props.sh <slug> <список> [--redo]
exec /usr/bin/python3 -B /opt/video-factory-own-broll/tools/props/props.py "$@"
