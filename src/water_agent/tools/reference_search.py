from water_agent.metadata.resolver import ReferenceResolver
from water_agent.metadata.discrete_families import get_parameter
from water_agent.metadata.param_resolver import resolve


class ReferenceSearchTool:
    def __init__(self, resolver: ReferenceResolver):
        self.resolver = resolver

    def search(self, field_name: str, query: str, modality: str | None = None) -> list[dict]:
        field_name = getattr(self.resolver, "FIELD_ALIASES", {}).get(field_name, field_name)
        # 1. Intercept parameter fields to consult discrete parameter families
        if field_name in ("parameter_code", "parameter", "characteristic", "usgsPCode"):
            result = resolve(query, {"modality": modality})
            rows = []
            for candidate in result.candidates:
                if candidate.get("target"):
                    rows.append({**candidate, "matched_field": "parameter_name",
                                 "matched_value": candidate["label"],
                                 "clarification_needed": "Which parameter do you mean?"})
                    continue
                code = candidate["code"]
                parameter = get_parameter(code)
                label = candidate["label"]
                if parameter and result.status != "choose":
                    label = f"{parameter.descriptor} ({parameter.unit_of_measure})"
                    if parameter.verified_records_nc:
                        label += f" - {parameter.verified_records_nc:,} NC records"
                row = {**candidate, "matched_field": "parameter_name", "matched_value": label,
                       "resolved_value": code}
                if result.status in ("choose", "ambiguous"):
                    row["clarification_needed"] = "Which parameter code would you like to query?"
                rows.append(row)
            return rows

        # 2. General ReferenceStore lookup (for daily continuous parameters and other fields)
        reference = self.resolver.get_reference(field_name)
        matches = self.resolver.store.search(reference, query)

        if matches:
            return [
                {
                    "matched_field": match["matched_field"],
                    "matched_value": match["matched_value"],
                    "resolved_value": match["resolved_value"],
                }
                for match in matches
            ]

        return []
