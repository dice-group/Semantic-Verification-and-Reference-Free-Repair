"""Phase 6: sample audit cases and export audit/sheet.html, audit/labels.csv, audit/key.json."""
from rwm.analysis.load import load_eval
from rwm.audit.export_html import export
from rwm.audit.sample import sample


def main():
    df = load_eval()
    cases = sample(df)
    export(cases)
    n_sp = sum(c["kind"] == "spurious" for c in cases)
    print(f"exported {len(cases)} cases ({n_sp} spurious, {len(cases) - n_sp} controls) to audit/")


if __name__ == "__main__":
    main()
