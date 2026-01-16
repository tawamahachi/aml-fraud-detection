#!/bin/bash

# Live Demo Launcher for AML Fraud Detection System
echo ""
echo "================================================================================"
echo "                  AML FRAUD DETECTION - LIVE DEMO LAUNCHER"
echo "================================================================================"
echo ""
echo "This script will run a live demonstration of the fraud detection system."
echo ""
echo "PREREQUISITES:"
echo "  1. API server must be running (python src/api/main.py)"
echo "  2. Required packages installed (pip install -r requirements.txt)"
echo ""
echo "Press Ctrl+C to stop the demo at any time."
echo ""
read -p "Press Enter to continue..."

python live_demo.py
