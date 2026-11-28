{# Angular helpers for azimuths in degrees (numeric in, numeric out). #}

{# Smallest angle between two bearings, in [0, 180]. #}
{% macro angle_diff(a, b) -%}
    abs(mod((({{ a }}) - ({{ b }}) + 540)::numeric, 360) - 180)
{%- endmacro %}

{# Circular mean of a set of bearings (aggregate), in [0, 360); null if no row matches.
   where: optional filter condition applied to the aggregates. #}
{% macro circular_mean(col, where=none) -%}
    {%- set f = ' filter (where ' ~ where ~ ')' if where else '' -%}
    mod((degrees(atan2(avg(sin(radians({{ col }}))){{ f }}, avg(cos(radians({{ col }}))){{ f }})) + 360)::numeric, 360)
{%- endmacro %}
