s3_config = {
    bucket_name = "bowiebuckettest", -- Replace with your S3 bucket name
    region = "us-east-1",
    source_filename = "output.txt",
    s3_object_key = "output.txt",
    downloaded_filename = "downloaded_output.txt",
    permitted_extensions = { ".txt", ".json", ".csv", ".log" }
}

local function get_extension(filename)
    return filename:match("^.+(%..+)$") or ""
end

-- Determines whether a file is permitted for S3 upload/download
function is_file_permitted(filename)
    local ext = string.lower(get_extension(filename))
    for _, allowed in ipairs(s3_config.permitted_extensions) do
        if ext == allowed then
            return true, string.format("Permitted file '%s' (%s)", filename, ext)
        end
    end
    return false, string.format("Blocked file '%s': extension '%s' not in Lua whitelist", filename, ext)
end

-- Processes storage operation details before Neo4j recording
function format_s3_event(operation, filename, bucket, status, size_bytes)
    return string.format("[%s] %s -> s3://%s/%s (%d bytes)", status, operation, bucket, filename, size_bytes)
end
