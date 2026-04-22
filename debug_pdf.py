import pdfplumber

PDF_PATH = "/Users/pierrealdag/Tools/projektplan/260420_Bauzeitenplan_Vorabzug 1.pdf"

with pdfplumber.open(PDF_PATH) as pdf:
    for i, page in enumerate(pdf.pages):
        print(f"\n=== SEITE {i+1} ===")

        # Tabellen
        tables = page.extract_tables()
        print(f"Tabellen gefunden: {len(tables)}")
        for j, table in enumerate(tables):
            print(f"  Tabelle {j+1}: {len(table)} Zeilen, erste Zeile: {table[0]}")

        # Rohtext
        text = page.extract_text()
        print(f"Rohtext (erste 500 Zeichen):\n{text[:500] if text else 'LEER'}")

        # Words mit Koordinaten (für Einrückung)
        words = page.extract_words()
        print(f"Words mit x0-Koordinaten (erste 10):")
        for w in words[:10]:
            print(f"  x0={w['x0']:.1f} text='{w['text']}'")
