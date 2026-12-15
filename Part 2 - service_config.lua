service_config = {
    service_name = "myshell.service",
    interval_seconds = 10,
    log_level = "INFO",
    operation_mode = "multiply",
    operand_a = 12,
    operand_b = 5
}

-- Lua processes and formats service events before they are stored in Neo4j
function process_service_event(event_type, status, raw_message)
    local enriched_msg = string.format("[%s][%s] %s", service_config.log_level, event_type, raw_message)
    local is_critical = (status == "FAILED")
    return enriched_msg, is_critical
end
