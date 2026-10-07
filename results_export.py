"""
results_export.py
───────────────────────────────────
Pure Markdown formatting for a show's results page -- no db access, no
tkinter. Takes a show row (or dict; an optional "brand_name" key is used
for the header line if present) and the show's unified card as already
returned by models.get_show_card(), and returns the full Markdown text.
"""


def format_show_results(show, card: list[dict]) -> str:
    lines = [f"# {show['name']}"]

    meta = [show["show_date"]]
    if show["venue"]:
        meta.append(show["venue"])
    brand_name = show["brand_name"] if "brand_name" in show.keys() else None
    if brand_name:
        meta.append(brand_name)
    lines.append(" — ".join(meta))

    overview = show["overview"] if "overview" in show.keys() else None
    if overview:
        lines.append("")
        lines.append(overview.strip())

    lines.append("")
    lines.append("## Card")

    for entry in card:
        lines.append("")
        if entry["kind"] == "match":
            lines.append(f"### {entry['match_type']}: {entry['participants']}")
            if entry.get("managers"):
                lines.append(f"*Manager(s): {entry['managers']}*")
            if entry.get("feuds"):
                lines.append(f"*Feud(s): {entry['feuds']}*")
            if entry["winner"]:
                result = f"**Winner:** {entry['winner']}"
                if entry["finish"]:
                    result += f" ({entry['finish']})"
                lines.append(result)
            elif entry["finish"]:
                lines.append(f"**Result:** {entry['finish']}")
            if entry.get("recap"):
                lines.append("")
                lines.append(entry["recap"].strip())
        else:
            header = f"### {entry['segment_type']}"
            if entry["participants"]:
                header += f": {entry['participants']}"
            lines.append(header)
            if entry.get("feuds"):
                lines.append(f"*Feud(s): {entry['feuds']}*")
            if entry["description"]:
                lines.append("")
                lines.append(entry["description"].strip())

    return "\n".join(lines) + "\n"
