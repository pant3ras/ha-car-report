"""Constants for Car Report."""

DOMAIN = "car_report"

STORAGE_VERSION = 1

CONF_NAME = "name"
CONF_VEHICLE_TYPE = "vehicle_type"
CONF_DISTANCE_UNIT = "distance_unit"
CONF_CURRENCY = "currency"
CONF_NOTIFY_SERVICE = "notify_service"
CONF_LEAD_DAYS = "lead_days"

VEHICLE_FUEL = "fuel"  # petrol, diesel, LPG
VEHICLE_ELECTRIC = "electric"
VEHICLE_PHEV = "phev"  # plug-in hybrid: both fuel and charge logs
VEHICLE_TYPES = [VEHICLE_FUEL, VEHICLE_ELECTRIC, VEHICLE_PHEV]

UNIT_KM = "km"
UNIT_MI = "mi"

DEFAULT_LEAD_DAYS = [30, 14, 7]
DEFAULT_CURRENCY = "RON"
DEFAULT_DISTANCE_UNIT = UNIT_KM

DOC_RCA = "rca"
DOC_CASCO = "casco"
DOC_ITP = "itp"
DOC_ROVINIETA = "rovinieta"
DOC_TYPES = [DOC_RCA, DOC_CASCO, DOC_ITP, DOC_ROVINIETA]

DOC_NAMES = {
    DOC_RCA: "RCA",
    DOC_CASCO: "Casco",
    DOC_ITP: "ITP",
    DOC_ROVINIETA: "Rovinieta",
}

LOG_ODOMETER = "odometer"
LOG_FUEL = "fuel"
LOG_CHARGE = "charge"
LOG_SERVICE = "service"
LOG_DOCUMENTS = "documents"
LOG_PARTS = "parts"  # things replaced after some time, e.g. first-aid kit, fire extinguisher
LOGS = [LOG_ODOMETER, LOG_FUEL, LOG_CHARGE, LOG_SERVICE, LOG_DOCUMENTS, LOG_PARTS]

SERVICE_CATEGORIES = ["service", "repair", "tyres", "inspection", "other"]

# Local hour at which reminders are sent (and the daily refresh runs just after midnight).
REMINDER_HOUR = 9

SIGNAL_UPDATE = DOMAIN + "_update_{}"

FRONTEND_URL = "/car_report/car-report-card.js"
