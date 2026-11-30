from shared.app import calendar_sync_handler


def handler(event, context):
    return calendar_sync_handler(event, context)
