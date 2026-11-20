# Adding a Frontier Model Profile (`docs/adding-a-profile.md`)

Prompt Vault formats prompts deterministically using YAML files in `/model-profiles/*.yaml`.

## 1. Profile Structure

Create `/model-profiles/<id>.yaml` matching `/model-profiles/schema.json`:

```yaml
id: mymodel
vendor: Vendor Name
applies_to:
  - "mymodel-*"
version: "1.0.0"
last_verified: "2026-11-20"
sources:
  - title: "Official Vendor Prompting Guide"
    url: "https://docs.vendor.example/prompting"
structure:
  style: xml # xml | markdown | mixed
  sections:
    Role:
      format: xml
      tag_or_heading: role
    Context:
      format: xml
      tag_or_heading: context
    Task:
      format: xml
      tag_or_heading: instructions
    Inputs:
      format: xml
      tag_or_heading: input_data
    Constraints:
      format: xml
      tag_or_heading: constraints
    Output:
      format: xml
      tag_or_heading: output_format
rules:
  - id: mymodel-xml-rule
    severity: info
    check_type: require_xml_tags
    message: "Vendor recommends wrapping sections in XML tags."
    source: "https://docs.vendor.example/prompting"
```

## 2. Honesty & Verification Rules

- **Every rule must cite an official vendor URL** in `sources`. Profiles without sources fail JSON Schema validation in CI.
- **90-Day Staleness Check:** Any profile whose `last_verified` date is older than 90 days automatically displays a `"Needs review"` badge in the UI.
- **Community Tips:** Any unverified tip must go under `community_tips` with `label: "Community tip, unverified"`.
