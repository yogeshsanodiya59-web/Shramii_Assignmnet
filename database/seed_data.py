"""Deterministic mock dataset matching the Shramii assignment scenario.

- 10 customers with scheduled visits for tomorrow
- 3 active technicians
- 4 waiting-list customers
"""

from __future__ import annotations

from typing import Any

TECHNICIANS: list[dict[str, Any]] = [
    {
        "technician_id": "TECH-01",
        "full_name": "Rajesh Verma",
        "phone": "+91-9810011001",
        "specialty": "AC, Refrigerator",
        "service_zone": "North & Central",
    },
    {
        "technician_id": "TECH-02",
        "full_name": "Suresh Yadav",
        "phone": "+91-9810011002",
        "specialty": "Washing Machine, Microwave",
        "service_zone": "South & West",
    },
    {
        "technician_id": "TECH-03",
        "full_name": "Imran Khan",
        "phone": "+91-9810011003",
        "specialty": "AC, Geyser, RO Purifier",
        "service_zone": "East & Central",
    },
]

CUSTOMERS: list[dict[str, Any]] = [
    {"customer_id": "CUST-001", "full_name": "Amit Sharma", "phone": "+91-9820000001", "address": "B-14 Sector 15, Noida", "landmark": "Near Hanuman Mandir", "preferred_language": "Hindi"},
    {"customer_id": "CUST-002", "full_name": "Priya Nair", "phone": "+91-9820000002", "address": "42 Indiranagar 2nd Stage", "landmark": "Opposite Metro Gate 3", "preferred_language": "English"},
    {"customer_id": "CUST-003", "full_name": "Rohan Gupta", "phone": "+91-9820000003", "address": "18 Malviya Nagar", "landmark": "Near City Park", "preferred_language": "Hinglish"},
    {"customer_id": "CUST-004", "full_name": "Sunita Devi", "phone": "+91-9820000004", "address": "C-9 Laxmi Nagar", "landmark": "Behind SBI Bank", "preferred_language": "Hindi"},
    {"customer_id": "CUST-005", "full_name": "Vikram Patel", "phone": "+91-9820000005", "address": "704 Green Heights", "landmark": "Near Reliance Fresh", "preferred_language": "English"},
    {"customer_id": "CUST-006", "full_name": "Meera Joshi", "phone": "+91-9820000006", "address": "27 Rajendra Nagar", "landmark": "Next to Apollo Pharmacy", "preferred_language": "Hinglish"},
    {"customer_id": "CUST-007", "full_name": "Deepak Verma", "phone": "+91-9820000007", "address": "115 Mayur Vihar Phase 1", "landmark": "Near Pocket 2 Market", "preferred_language": "Hindi"},
    {"customer_id": "CUST-008", "full_name": "Ananya Iyer", "phone": "+91-9820000008", "address": "91 Vasant Kunj", "landmark": "Beside DLF Promenade", "preferred_language": "English"},
    {"customer_id": "CUST-009", "full_name": "Karan Malhotra", "phone": "+91-9820000009", "address": "56 Rohini Sector 7", "landmark": "Near Sai Baba Chowk", "preferred_language": "Hinglish"},
    {"customer_id": "CUST-010", "full_name": "Neha Kapoor", "phone": "+91-9820000010", "address": "33 Pitampura", "landmark": "Near TV Tower", "preferred_language": "English"},
    # Waiting list customers
    {"customer_id": "CUST-101", "full_name": "Sanjay Tiwari", "phone": "+91-9820000101", "address": "8 Shastri Nagar", "landmark": "Near Mother Dairy", "preferred_language": "Hindi"},
    {"customer_id": "CUST-102", "full_name": "Kavita Rao", "phone": "+91-9820000102", "address": "19 Saket Block J", "landmark": "Opposite Select Citywalk", "preferred_language": "English"},
    {"customer_id": "CUST-103", "full_name": "Arjun Mehta", "phone": "+91-9820000103", "address": "64 Dwarka Sector 10", "landmark": "Near Sports Complex", "preferred_language": "Hinglish"},
    {"customer_id": "CUST-104", "full_name": "Pooja Mishra", "phone": "+91-9820000104", "address": "12 Janakpuri West", "landmark": "Near District Centre", "preferred_language": "Hindi"},
]

VISITS: list[dict[str, Any]] = [
    {"booking_id": "BK-1001", "customer_id": "CUST-001", "appliance": "AC", "reported_issue": "Not cooling properly", "scheduled_slot": "09:00-11:00"},
    {"booking_id": "BK-1002", "customer_id": "CUST-002", "appliance": "Washing Machine", "reported_issue": "Water not draining", "scheduled_slot": "09:00-11:00"},
    {"booking_id": "BK-1003", "customer_id": "CUST-003", "appliance": "Refrigerator", "reported_issue": "Freezer frost buildup", "scheduled_slot": "11:00-13:00"},
    {"booking_id": "BK-1004", "customer_id": "CUST-004", "appliance": "AC", "reported_issue": "Water dripping from indoor unit", "scheduled_slot": "11:00-13:00"},
    {"booking_id": "BK-1005", "customer_id": "CUST-005", "appliance": "Microwave", "reported_issue": "Not heating food", "scheduled_slot": "11:00-13:00"},
    {"booking_id": "BK-1006", "customer_id": "CUST-006", "appliance": "Geyser", "reported_issue": "No hot water", "scheduled_slot": "14:00-16:00"},
    {"booking_id": "BK-1007", "customer_id": "CUST-007", "appliance": "AC", "reported_issue": "Loud vibration sound", "scheduled_slot": "14:00-16:00"},
    {"booking_id": "BK-1008", "customer_id": "CUST-008", "appliance": "RO Purifier", "reported_issue": "Low water flow", "scheduled_slot": "14:00-16:00"},
    {"booking_id": "BK-1009", "customer_id": "CUST-009", "appliance": "Washing Machine", "reported_issue": "Spin cycle stops midway", "scheduled_slot": "16:00-18:00"},
    {"booking_id": "BK-1010", "customer_id": "CUST-010", "appliance": "Refrigerator", "reported_issue": "Door seal loose", "scheduled_slot": "16:00-18:00"},
]

WAITING_LIST: list[dict[str, Any]] = [
    {"waitlist_id": "WL-01", "customer_id": "CUST-101", "appliance": "AC", "reported_issue": "Gas refill check", "landmark": "Near Mother Dairy", "preferred_slot": "09:00-11:00", "priority": 1},
    {"waitlist_id": "WL-02", "customer_id": "CUST-102", "appliance": "Washing Machine", "reported_issue": "Door lock stuck", "landmark": "Opposite Select Citywalk", "preferred_slot": "11:00-13:00", "priority": 1},
    {"waitlist_id": "WL-03", "customer_id": "CUST-103", "appliance": "Geyser", "reported_issue": "Thermostat trip issue", "landmark": "Near Sports Complex", "preferred_slot": "14:00-16:00", "priority": 2},
    {"waitlist_id": "WL-04", "customer_id": "CUST-104", "appliance": "Refrigerator", "reported_issue": "Compressor humming", "landmark": "Near District Centre", "preferred_slot": "16:00-18:00", "priority": 2},
]
