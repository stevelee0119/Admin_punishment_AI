"""설치본(PyInstaller) 진입점. app.main을 패키지로 불러 상대 import가 동작하게 한다."""
from app.main import main

if __name__ == "__main__":
    main()
