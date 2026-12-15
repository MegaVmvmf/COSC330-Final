app_config = {
    username = "ec2_student",
    product_bonus = 10,
    subtract_offset = 0
}

function custom_subtract(x, y)
    local raw_diff = py_subtract(x, y)
    local adjusted = raw_diff - app_config.subtract_offset
    if app_config.subtract_offset ~= 0 then
        print(string.format("[Lua Offset Applied] Adjusted result: %d", adjusted))
    end
    return adjusted
end

function custom_product(x, y)
    local raw_prod = py_product(x, y)
    local final_val = raw_prod + app_config.product_bonus
    print(string.format("[Lua Bonus +%d Applied] Final result: %d", app_config.product_bonus, final_val))
    return final_val
end
