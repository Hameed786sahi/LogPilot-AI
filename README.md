# 🛰️ LogPilot AI

**Understand Your Computer. Detect Problems. Find Solutions.**

An AI-powered Windows system monitoring and troubleshooting platform that collects
real-time Windows Event Logs, analyzes system events, investigates root causes with
Google Gemini, and explains technical problems in plain English.

---

## 🎯 Problem

Windows generates thousands of technical event logs. Ordinary users cannot interpret
them, identify why applications crash, or know what to do next. Existing monitoring
tools show technical data without explaining it.

## 💡 Solution

LogPilot AI bridges the gap with:

- **Real-time collection** of Application + System event logs
- **AI-powered analysis** using Google Gemini 3 Flash
- **4-role agentic investigation** (Event Analyst → Root Cause Investigator →
  Solution Advisor → Verification Agent)
- **Conversational assistant** connected to the real SQLite database
- **Troubleshooting workflow** with verification of fix attempts
- **Dark-themed dashboard** with 6 pages

---

## ✨ Features

| Feature | Description |
|---|---|
| Real-time Windows event collection | PowerShell `Get-WinEvent` every 5s, deduplicated |
| Live system metrics | CPU, RAM, Disk, Network, top processes |
| Intelligent dashboard | KPIs, severity charts, recent events, search/filter |
| AI event analysis | Plain-English explanation + evidence citations |
| Root cause investigation | Primary + alternative hypotheses with confidence |
| Solution recommendations | Prioritized safe actions, expected outcomes, risk levels |
| Conversational AI assistant | Ask questions about your logs in plain English |
| Incident management | Save investigations, mark fixes attempted, verify recurrence |
| Demo mode | Synthetic sample events, clearly tagged, never mixed with live |
| Security | Read-only monitoring, PII redaction, no auto-execution |

---

## 🚀 Quick Start

### Prerequisites

- Windows 10 or 11
- Python 3.11 or 3.12
- Gemini API key from [Google AI Studio](https://aistudio.google.com/apikey)

### Installation

```powershell
# 1. Create virtual environment
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install dependencies
pip install -r requirements.txt

# 3. Configure environment
Copy-Item .env.example .env
# Edit .env and add your GEMINI_API_KEY

# 4. Run the dashboard
streamlit run app.py