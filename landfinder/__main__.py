import warnings

warnings.filterwarnings("ignore")  # before requests and BeautifulSoup load

from .cli import main  # noqa: E402

if __name__ == "__main__":
    main()
