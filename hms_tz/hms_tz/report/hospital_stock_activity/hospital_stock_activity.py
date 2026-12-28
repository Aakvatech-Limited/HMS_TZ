from hms_tz.hospital_audit import execute_report


def execute(filters=None):
    return execute_report("consumption", filters)
