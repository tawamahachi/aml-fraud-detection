# AML Fraud Detection System - Demo Features

## 🎯 Enhanced Demo Dashboard

Your demo-ready system is now complete with all requested features!

### 1. ✅ Enhanced Dashboard

**Location**: `http://localhost:8000/enhanced-dashboard`

**Features**:
- Live transaction monitoring with real-time updates
- Statistics grid showing:
  - Total transactions
  - Blocked transactions
  - Flagged for review
  - Sanctions matches
  - Fraud detection rate
- Beautiful gradient UI with professional styling
- Filtering by risk level and status
- Search functionality

### 2. ✅ Clickable Transaction Details

Click on any transaction to see:
- **Full Transaction Information**
  - Transaction ID, timestamp, amount
  - Sender and receiver details
  - Countries and transaction type

- **Risk Assessment**
  - Overall risk level (CRITICAL/HIGH/MEDIUM/LOW)
  - Fraud confidence score
  - Sanctions match status
  - Current status (BLOCKED/FLAGGED/CLEARED)

- **Required Actions**
  - Specific actions needed based on risk
  - Compliance requirements
  - Escalation steps

### 3. ✅ Sanctions Screening Panel

**Right-side panel shows**:
- Real-time sanctions screening results
- Match details:
  - Entity name and type
  - Sanctions list (OFAC, UN, EU)
  - Match type (exact, fuzzy, alias)
  - Nationality and program
  - Confidence percentage with visual bar
- Clear "No Match" indicators for clean transactions
- Warnings for sanctioned entities

### 4. ✅ Exportable Reports

**Export Button** on dashboard generates:

**Formats Available**:
- ✅ **Excel** (.xlsx) - Multi-sheet with summary, transactions, and risk analysis
- ✅ **CSV** (.csv) - Simple spreadsheet format
- ✅ **JSON** (.json) - Machine-readable format
- ✅ **PDF** (.txt) - Text-based report (can be enhanced to real PDF)

**Report Includes**:
- Report ID and timestamp
- Period covered
- Total blocked transactions
- Total amount blocked
- Detailed transaction list
- Risk analysis breakdown
- Country distribution
- Amount range analysis

**API Endpoint**: `/api/v1/reports/export`

---

## 🚀 How to Launch the Demo

### Quick Start

```bash
python DEMO_LAUNCH.py
```

Then open: `http://localhost:8000/enhanced-dashboard`

### Manual Start

```bash
cd src/api
python main.py
```

---

## 🎬 Demo Workflow

### 1. Open Dashboard
Navigate to `http://localhost:8000/enhanced-dashboard`

### 2. View Live Transactions
- See real-time transaction feed
- Notice different risk levels (color-coded)
- Observe blocked transactions (red background)

### 3. Click on a Transaction
- Click any transaction card
- Modal opens with full details
- See fraud scores, risk level, sanctions status

### 4. View Sanctions Panel
- Right panel updates automatically
- Shows sanctions screening results
- Visual confidence bars
- Detailed match information

### 6. Export Report
- Click "📥 Export Blocked Transactions" button
- Choose format (Excel/CSV/JSON)
- File downloads automatically
- Open to see comprehensive report

---

## 📊 API Endpoints

### Transaction Screening
```
POST /api/v1/screen
```
Screen a transaction for fraud and sanctions

### Get Alerts
```
GET /api/v1/alerts
```
Get all alerts with filtering

### Get Transaction Details
```
GET /api/v1/transactions/{transaction_id}
```
Get specific transaction details

### Export Report
```
POST /api/v1/reports/export?format=excel&days=7
```
Generate and export blocked transaction report

### Dashboard Stats
```
GET /api/v1/stats
```
Get dashboard statistics

---

## 🎨 Visual Features

### Color Coding
- **Red**: CRITICAL risk / BLOCKED
- **Orange**: HIGH risk / FLAGGED
- **Blue**: MEDIUM risk
- **Green**: LOW risk / CLEARED

### Animations
- Smooth modal transitions
- Pulsing live indicator
- Hover effects on cards
- Loading animations

### Responsive Design
- Works on desktop and tablets
- Adaptive grid layout
- Mobile-friendly filters

---

## 📁 Generated Files

### Reports
Location: `data/reports/`
- `BTR-YYYYMMDD-HHMMSS.xlsx` - Excel reports
- `BTR-YYYYMMDD-HHMMSS.csv` - CSV reports
- `BTR-YYYYMMDD-HHMMSS.json` - JSON reports

### Sanctions Lists
Location: `data/sanctions_lists/`
- Downloaded from OFAC, UN, EU APIs
- Cached locally for performance

---

## 🔧 Customization

### Change Demo Data
Edit `enhanced_dashboard.html`:
```javascript
function generateMockTransactions() {
    // Modify this function to change demo data
}
```

### Adjust Auto-Refresh
```javascript
// Line ~140 in enhanced_dashboard.html
setInterval(loadTransactions, 5000);  // 5 seconds
```

### Export Format
```bash
# Default: Excel
curl -X POST "http://localhost:8000/api/v1/reports/export?format=csv"
```

---

## 🎯 Key Demo Points

### For Stakeholders
1. **Real-time Monitoring**: Show live transaction feed
2. **Risk-Based Approach**: Point out color-coded risk levels
3. **Sanctions Integration**: Click on sanctioned transaction
4. **Compliance Reports**: Export and open Excel report

### Technical Features
1. **ML-Based Detection**: Isolation Forest + LightGBM
2. **Fuzzy Matching**: Sanctions screening with aliases
3. **API Integration**: OFAC, UN, EU sanctions lists
4. **Export Capabilities**: Multiple formats

---

## 🐛 Troubleshooting

### Dashboard not loading?
```bash
# Check if server is running
curl http://localhost:8000/health
```

### No transactions showing?
- Demo uses mock data by default
- Check browser console for errors
- Ensure JavaScript is enabled

### Export not working?
- Check `data/reports/` directory exists
- Ensure write permissions
- Check API logs for errors

---

## 📞 Support

For issues or questions:
1. Check server console logs
2. Check browser console (F12)
3. Review API docs at `/docs`
4. Check generated reports in `data/reports/`

---

**Demo is ready! 🎉**

Access at: `http://localhost:8000/enhanced-dashboard`
