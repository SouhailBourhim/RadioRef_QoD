{#
  Parsing helpers for ANFR raw text (docs/data_dictionary.md §2): blank or ' ' means
  missing, decimals use a comma, dates are dd/mm/yyyy, coordinates are DMS + hemisphere.
#}

{# Text with a decimal comma -> numeric; blank -> null. #}
{% macro fr_decimal(col) -%}
    replace(nullif(trim({{ col }}), ''), ',', '.')::numeric
{%- endmacro %}

{# dd/mm/yyyy -> date; blank -> null. #}
{% macro fr_date(col) -%}
    to_date(nullif(trim({{ col }}), ''), 'DD/MM/YYYY')
{%- endmacro %}

{# Blank -> null, otherwise the trimmed text. #}
{% macro blank_to_null(col) -%}
    nullif(trim({{ col }}), '')
{%- endmacro %}

{# Degrees, minutes, seconds and a hemisphere letter -> signed decimal degrees.
   negative_hemi is 'S' for latitude, 'W' for longitude. #}
{% macro dms_to_deg(deg, min, sec, hemi, negative_hemi) -%}
    (case when {{ hemi }} = '{{ negative_hemi }}' then -1 else 1 end)
    * ({{ deg }}::numeric + {{ min }}::numeric / 60 + {{ sec }}::numeric / 3600)
{%- endmacro %}

{# Frequency in the ANFR unit (K, M, G) -> MHz. #}
{% macro to_mhz(value_col, unit_col) -%}
    {{ fr_decimal(value_col) }} * case {{ unit_col }} when 'K' then 0.001 when 'M' then 1 when 'G' then 1000 end
{%- endmacro %}

{# Mobile operators as a SQL list, from var('mobile_operators'). #}
{% macro mobile_operators() -%}
    ({{ var('mobile_operators') | join(', ') }})
{%- endmacro %}
