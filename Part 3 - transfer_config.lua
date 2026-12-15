transfer_config = {
    bind_address = "0.0.0.0",
    server_public_ip = "18.217.115.175",
    port = 9000,
    max_file_size = 10 * 1024 * 1024,
    destination_prefix = "received_",
    allowed_extensions = { ".txt", ".csv", ".json", ".log" }
}

function is_public_ip(ip)
    if ip:match("^127%.") or ip:match("^10%.") or ip:match("^192%.168%.") then
        return false
    end
    local second_octet = tonumber(ip:match("^172%.(%d+)%."))
    if second_octet and second_octet >= 16 and second_octet <= 31 then
        return false
    end
    return ip:match("^%d+%.%d+%.%d+%.%d+$") ~= nil
end

local function get_extension(filename)
    return filename:match("^.+(%..+)$") or ""
end

function validate_transfer(filename, file_size, peer_ip)
    if peer_ip and not is_public_ip(peer_ip) then
        return false, string.format("Rejected: IP %s is not a public IPv4 address.", peer_ip)
    end
    if file_size <= 0 then
        return false, "Rejected: File is empty (0 bytes)."
    end
    if file_size > transfer_config.max_file_size then
        return false, string.format("Rejected: Size %d exceeds 10 MB limit.", file_size)
    end

local ext = string.lower(get_extension(filename))
    local permitted = false
    for _, allowed in ipairs(transfer_config.allowed_extensions) do
        if ext == allowed then
            permitted = true
            break
        end
    end

    if not permitted then
        return false, string.format("Rejected: Extension '%s' is not permitted.", ext)
    end

    return true, transfer_config.destination_prefix .. filename
end

function prepare_neo4j_record(status, filename, size_bytes, checksum)
    return string.format("[%s] %s (%d bytes) sha256=%s", status, filename, size_bytes, string.sub(checksum, 1, 12))
end
