### 4.3.2 Normalised Databases

**Table 1: Customer**

| Attribute | Data Type | Description |
| :--- | :--- | :--- |
| customer_id (PK) | INT / UUID | Unique identifier for the customer |
| first_name | VARCHAR | Customer's first name |
| last_name | VARCHAR | Customer's last name |
| date_of_birth | DATE | Customer's date of birth |
| national_id | VARCHAR | SSN or national identity number |
| risk_rating | VARCHAR | Current computed risk tier (Low, Medium, High) |
| watchlisted | BOOLEAN | Flag indicating if currently matched on a sanctions list |

<br>

**Table 2: Account**

| Attribute | Data Type | Description |
| :--- | :--- | :--- |
| account_id (PK) | INT / UUID | Unique account identifier |
| customer_id (FK) | INT / UUID | References the customer who owns the account |
| account_type | VARCHAR | Type of account (e.g., Savings, Checking, Corporate) |
| balance | DECIMAL | Current account balance |
| currency | VARCHAR | Currency code (e.g., USD, EUR) |
| status | VARCHAR | Account status (Active, Suspended, Closed) |

<br>

**Table 3: Transaction**

| Attribute | Data Type | Description |
| :--- | :--- | :--- |
| transaction_id (PK) | INT / UUID | Unique transaction identifier |
| sender_account_id (FK) | INT / UUID | References the originating account |
| receiver_account_id (FK)| INT / UUID | References the destination account |
| amount | DECIMAL | Transaction amount |
| currency | VARCHAR | Transaction currency |
| timestamp | DATETIME | When the transaction occurred |
| transaction_type | VARCHAR | Method of transfer (Wire, ACH, Cash Deposit) |

<br>

**Table 4: Watchlist**

| Attribute | Data Type | Description |
| :--- | :--- | :--- |
| watchlist_id (PK) | INT / UUID | Unique watchlist entry identifier |
| entity_name | VARCHAR | Name of the sanctioned individual or organization |
| entity_type | VARCHAR | Classification (Individual, Company, Vessel) |
| list_source | VARCHAR | Origin of the list (OFAC, UN, EU) |
| date_added | DATE | Date the entity was added to the watchlist |

<br>

**Table 5: Compliance_Alert**

| Attribute | Data Type | Description |
| :--- | :--- | :--- |
| alert_id (PK) | INT / UUID | Unique alert identifier |
| transaction_id (FK) | INT / UUID | References the flagged transaction |
| trigger_source | VARCHAR | System that triggered it (Sanctions, Graph, ML) |
| risk_score | DECIMAL | Computed anomaly/risk score |
| status | VARCHAR | Alert state (Open, Investigating, Escalated, Closed) |
| created_at | DATETIME | Timestamp when the alert was generated |

<br>

**Table 6: SAR (Suspicious Activity Report)**

| Attribute | Data Type | Description |
| :--- | :--- | :--- |
| sar_id (PK) | INT / UUID | Unique SAR identifier |
| alert_id (FK) | INT / UUID | References the cascaded compliance alert |
| investigator_id | INT / UUID | ID of the compliance officer handling the case |
| narrative | TEXT | Detailed explanation of the suspicious activity |
| filed_date | DATETIME | When the report was filed to regulatory bodies |
| status | VARCHAR | Document state (Draft, Submitted, Acknowledged) |
