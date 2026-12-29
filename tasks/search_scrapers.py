import locale
import urllib.parse
import webbrowser

def open_url_in_browser(url: str) -> tuple[bool, str]:
    try:
        if webbrowser.open(url):
            return True, f"Opened {url} in your default browser."
    except Exception as e:
        print(f"Opening the browser failed: {type(e).__name__}")
    return False, "I couldn't open your browser."

def launch_search(query: str, site: str = "google") -> tuple[bool, str]:
    amazon = "in" if "India" in (locale.getlocale()[0] or "") else "com"
    name, address = {
        "youtube": ("YouTube", "https://www.youtube.com/results?search_query="),
        "amazon": ("Amazon", f"https://www.amazon.{amazon}/s?k=")
    }.get(site.lower(), ("Google", "https://www.google.com/search?q="))
    success, message = open_url_in_browser(address + urllib.parse.quote(query, safe=""))
    return success, f"Searching {name} for {query}." if success else message
