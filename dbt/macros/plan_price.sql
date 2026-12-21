{% macro plan_price(plan_col) -%}
    case {{ plan_col }} when 'pro' then 15.00 when 'team' then 49.00 end
{%- endmacro %}
