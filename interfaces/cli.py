import sys
from core import db
from core.parser import process_input


def main():
    db.init_db()

    if len(sys.argv) < 2:
        print("Upotreba:")
        print('  python -m interfaces.cli "kafa 3.5"')
        print('  python -m interfaces.cli "! zovi zubara"')
        print("  python -m interfaces.cli danas")
        return

    text = " ".join(sys.argv[1:])

    if text.lower() == "danas":
        tasks = db.get_open_tasks()
        print("\nOtvorene obaveze:")
        for t in tasks:
            print(f"  {t['id']}. {t['text']}")
        _, total = db.get_month_expenses()
        print(f"\nUkupno troskova ovaj mjesec: {total:.2f} KM\n")
        return

    print(process_input(text))


if __name__ == "__main__":
    main()
