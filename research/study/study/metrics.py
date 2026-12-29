def calculate_sus(answers):
    """Return the standard 0–100 SUS score, or None for incomplete input."""
    values = []
    for index in range(1, 11):
        try:
            value = int(answers[f"sus_{index}"])
        except (KeyError, TypeError, ValueError):
            return None
        if value < 1 or value > 5:
            return None
        values.append(value - 1 if index % 2 else 5 - value)
    return sum(values) * 2.5

