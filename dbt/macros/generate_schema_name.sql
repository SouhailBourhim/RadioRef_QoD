{#
  Use the custom schema name as-is (staging, ref...) instead of dbt's default
  "<target_schema>_<custom_schema>", so models land in the schemas the rest of the
  project (QoD checks, reports, agent) expects.
#}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- if custom_schema_name is none -%}
        {{ target.schema }}
    {%- else -%}
        {{ custom_schema_name | trim }}
    {%- endif -%}
{%- endmacro %}
