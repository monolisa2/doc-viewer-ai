"""PyInstaller 시작 파일."""
import multiprocessing

if __name__ == "__main__":
    multiprocessing.freeze_support()      # 파일 읽기용 프로세스가 이 실행 파일로 다시 뜰 때 필요하다
    from docfinder.app import main
    raise SystemExit(main())
