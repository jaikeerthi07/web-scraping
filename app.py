import streamlit as st
import requests
from bs4 import BeautifulSoup
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.common.action_chains import ActionChains
from webdriver_manager.chrome import ChromeDriverManager
import pandas as pd
from datetime import datetime
import json
import gspread
from google.oauth2.service_account import Credentials
import io
import csv
import time
import traceback
import sys
import subprocess
import os
import random
from urllib.parse import unquote
import re

# ---------------- CONFIG ---------------- #
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive"
]

# ------------- HELPER: BROWSER SETUP ------------- #
def get_driver():
    """Initialize Selenium WebDriver with anti-detection options."""
    options = Options()
    
    # Headless mode can be detected, but indispensable for servers.
    # Try to make it look like a real browser.
    options.add_argument("--headless=new") 
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--disable-gpu")
    options.add_argument(f"user-agent={USER_AGENT}")
    options.add_argument("--window-size=1920,1080")
    
    # Anti-detection
    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_experimental_option("excludeSwitches", ["enable-automation"])
    options.add_experimental_option('useAutomationExtension', False)
    
    # Init Driver
    try:
        driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=options)
        return driver
    except Exception as e:
        st.error(f"Failed to initialize Chrome Driver: {e}")
        return None

# ------------- GOOGLE SHEETS HELPER ------------- #
def connect_sheets(service_account_info):
    """Connect to Google Sheets using the uploaded JSON or CSV dict."""
    creds = Credentials.from_service_account_info(service_account_info, scopes=SCOPES)
    client = gspread.authorize(creds)
    return client

def parse_credentials_csv(file):
    """Parse a CSV file to extracting Google Credentials."""
    try:
        df = pd.read_csv(file)
        if "Key" in df.columns and "Value" in df.columns:
            return dict(zip(df["Key"], df["Value"]))
        elif len(df) > 0:
            data = df.iloc[0].to_dict()
            if "private_key" in data:
                data["private_key"] = data["private_key"].replace("\\n", "\n")
            return data
    except Exception as e:
        st.error(f"CSV Parsing Error: {e}")
        return None

def save_to_sheet(client, spreadsheet_id_or_name, worksheet_name, data):
    """Save the dataframe to a Google Sheet."""
    try:
        try:
            sheet = client.open(spreadsheet_id_or_name)
        except gspread.SpreadsheetNotFound:
            sheet = client.open_by_key(spreadsheet_id_or_name)
            
        try:
            worksheet = sheet.worksheet(worksheet_name)
        except gspread.WorksheetNotFound:
            worksheet = sheet.add_worksheet(title=worksheet_name, rows=100, cols=20)
        
        if not worksheet.get_all_values():
            worksheet.append_row(data.columns.tolist())
        
        worksheet.append_rows(data.values.tolist())
        return True, "Success"
    except Exception as e:
        return False, str(e)

# ------------- PLATFORM: GENERIC ------------- #
def scrape_generic_selenium(url, schema, use_js, pagination_sel=None, deep_link_sel=None, screenshots=False):
    
    # Enforce JS if advanced features needed
    if pagination_sel or deep_link_sel or screenshots:
        use_js = True

    results = []
    
    # Setup Screenshot Dir
    if screenshots:
        if not os.path.exists("screenshots"):
            os.makedirs("screenshots")

    def extract_from_html(html_content, current_url):
        soup = BeautifulSoup(html_content, "html.parser")
        extracted = {}
        max_len = 0
        
        # Standard List Extraction
        for col, selector in schema.items():
            if not selector.strip(): continue
            elements = soup.select(selector)
            texts = [e.get_text(" ", strip=True) for e in elements]
            extracted[col] = texts
            max_len = max(max_len, len(texts))
            
        # Align lengths
        if max_len == 0:
            max_len = 1
            for col in extracted:
                if not extracted[col]: extracted[col] = [""]
        
        rows = []
        for i in range(max_len):
            row = {"source_url": current_url}
            for col in extracted:
                val = extracted[col][i] if i < len(extracted[col]) else ""
                row[col] = val
            rows.append(row)
        return rows

    # --- SELENIUM FLOW ---
    if use_js:
        driver = get_driver()
        if not driver: return pd.DataFrame()
        
        try:
            page_num = 1
            while True:
                st.toast(f"Scraping Page {page_num}...", icon="📄")
                try:
                    driver.get(url)
                    time.sleep(3) # Wait for load
                except Exception as e:
                    st.error(f"Navigation error: {e}")
                    break

                if screenshots:
                    fname = f"screenshots/page_{page_num}_{int(time.time())}.png"
                    driver.save_screenshot(fname)
                    st.toast("Screenshot Saved", icon="📸")

                # --- BRANCH: DEEP SCRAPING ---
                if deep_link_sel:
                    st.toast("Finding detailed links...", icon="🔗")
                    # Get all detail links
                    links = driver.find_elements(By.CSS_SELECTOR, deep_link_sel)
                    
                    link_urls = []
                    for l in links:
                        u = l.get_attribute("href")
                        if u: link_urls.append(u)
                    
                    # Visit each detail page
                    link_urls = list(set(link_urls)) # Unique
                    st.info(f"Found {len(link_urls)} items to deep scrape.")
                    
                    for idx, link_url in enumerate(link_urls):
                        st.toast(f"Scraping Item {idx+1}/{len(link_urls)}", icon="📦")
                        try:
                            driver.get(link_url)
                            time.sleep(2)
                            
                            if screenshots:
                                driver.save_screenshot(f"screenshots/item_{idx}_{int(time.time())}.png")
                                
                            d_content = driver.page_source
                            d_rows = extract_from_html(d_content, link_url)
                            results.extend(d_rows)
                        except Exception as de:
                            st.warning(f"Failed to scrape item {link_url}: {de}")
                            
                    # Restore Context if needed (generic usually paginates from list)
                    # For simplicty we just go back to List URL if pagination is needed
                    driver.get(url) 
                    time.sleep(2)
                            
                else:
                    # --- NORMAL SCRAPING ---
                    content = driver.page_source
                    rows = extract_from_html(content, driver.current_url)
                    results.extend(rows)

                # --- PAGINATION CHECK ---
                if pagination_sel and page_num < 5: 
                    try:
                        next_btns = driver.find_elements(By.CSS_SELECTOR, pagination_sel)
                        if next_btns and next_btns[0].is_displayed():
                            st.toast("Clicking Next Page...", icon="➡️")
                            next_btns[0].click()
                            time.sleep(3)
                            page_num += 1
                            url = driver.current_url
                            continue 
                        else:
                            break 
                    except:
                        break
                else:
                    break 

        finally:
            driver.quit()

    # --- FALLBACK REQUESTS FLOW (Simple) ---
    else:
        headers = {"User-Agent": USER_AGENT}
        r = requests.get(url, headers=headers, timeout=15)
        results = extract_from_html(r.text, url)

    # Convert to DF
    if results:
        df = pd.DataFrame(results)
        df["scraped_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        return df
    return pd.DataFrame()


# ------------- PLATFORM: YOUTUBE ------------- #
def scrape_youtube_selenium(url):
    data = []
    st.toast("Starting YouTube Scraper...", icon="▶️")
    
    try:
        driver = get_driver()
        if not driver: return pd.DataFrame()
        
        st.toast("Loading Video...", icon="⏳")
        driver.get(url)
        time.sleep(5)
        
        # Extract metadata
        title = driver.title
        
        # 1. Handle Consent Popups
        try:
            reject = driver.find_elements(By.XPATH, "//*[contains(text(), 'Reject all')]")
            if reject and reject[0].is_displayed():
                reject[0].click()
                st.toast("Closed Popup", icon="🍪")
        except:
            pass

        # 2. Scroll Logic
        st.toast("Scrolling for comments...", icon="📜")
        
        driver.execute_script("window.scrollTo(0, 600)")
        time.sleep(2)
        
        for i in range(1, 4):
            driver.execute_script("window.scrollBy(0, 1000)")
            time.sleep(2)
            
        try:
            WebDriverWait(driver, 10).until(EC.presence_of_element_located((By.TAG_NAME, "ytd-comment-thread-renderer")))
        except:
            st.toast("Retrying scroll...", icon="🔄")
            driver.execute_script("window.scrollTo(0, document.body.scrollHeight)")
            time.sleep(3)

        body = driver.find_element(By.TAG_NAME, 'body')
        for _ in range(3):
            body.send_keys(Keys.END)
            time.sleep(1.5)
            
        content = driver.page_source
        driver.quit()
        st.toast("Parsing data...", icon="✅")

        soup = BeautifulSoup(content, "html.parser")
        
        comments = soup.select("ytd-comment-thread-renderer")
        
        if not comments:
            comments = soup.select("ytd-comment-view-model")
            
        for c in comments:
            try:
                author = c.select_one("#author-text span") or c.select_one("a.ytd-channel-name") or c.select_one(".ytd-channel-name")
                text = c.select_one("#content-text") or c.select_one(".ytd-expander") or c.select_one("yt-formatted-string#content-text")
                likes = c.select_one("#vote-count-middle") or c.select_one("#vote-count-left") or c.select_one("span#vote-count-middle")
                
                author_txt = author.get_text(strip=True) if author else "Unknown"
                text_txt = text.get_text(strip=True) if text else ""
                likes_txt = likes.get_text(strip=True) if likes else "0"
                
                if text_txt: 
                    data.append({
                        "Video": title, 
                        "Author": author_txt, 
                        "Comment": text_txt, 
                        "Likes": likes_txt
                    })
            except:
                continue
    except Exception as e:
         st.error(f"YouTube Scraper Error: {e}")
         return pd.DataFrame([{"Error": str(e)}])
    
    if not data:
        data.append({"Video": "No comments found", "Author": "", "Comment": "Try a different video or check internet", "Likes": ""})
        
    return pd.DataFrame(data)

# ------------- PLATFORM: LINKEDIN PROFILE (Single) ------------- #
def scrape_linkedin_selenium(url, li_at_cookie=""):
    st.toast("Connecting to LinkedIn...", icon="🔗")
    
    if not url.startswith("http"):
        url = "https://" + url
        
    data = {}
        
    try:
        driver = get_driver()
        if not driver: return pd.DataFrame()

        # 1. AUTHENTICATION / GHOST MODE
        use_cookie = False
        
        if not li_at_cookie or len(li_at_cookie) < 20:
            st.info("Guest Mode: Using Mobile Emulation...")
            pass
        else:
            use_cookie = True
            driver.get("https://www.linkedin.com")
            driver.add_cookie({
                "name": "li_at",
                "value": li_at_cookie,
                "domain": ".linkedin.com",
                "path": "/"
            })

        st.toast("Navigating to Profile...", icon="🚀")
        try:
            driver.get(url)
            time.sleep(3)
        except Exception as nav_err:
            driver.quit()
            return pd.DataFrame([{"Error": f"Navigation Failed: {nav_err}"}])
        
        if "authwall" in driver.current_url or "login" in driver.current_url or "signup" in driver.current_url:
            if use_cookie:
                st.error("Login Failed! Your Cookie might be invalid.")
                driver.quit()
                return pd.DataFrame([{"Error": "Invalid Cookie / Redirect"}])
            else:
                pass 

        driver.execute_script("window.scrollTo(0, document.body.scrollHeight/2)")
        time.sleep(1)
        driver.execute_script("window.scrollTo(0, document.body.scrollHeight)")
        time.sleep(2)
        
        content = driver.page_source
        driver.quit()
        
    except Exception as e:
        st.error(f"LinkedIn System Error: {e}")
        return pd.DataFrame([{"Error": f"Access Failed: {e}"}])
        
    soup = BeautifulSoup(content, "html.parser")
    
    name_tag = soup.select_one("h1") or soup.select_one(".org-top-card-summary__title") or soup.select_one(".top-card-layout__title")
    data["Name"] = name_tag.get_text(strip=True) if name_tag else "Unknown"
    
    headline_tag = soup.select_one(".text-body-medium") or soup.select_one(".org-top-card-summary__tagline") or soup.select_one(".top-card-layout__headline")
    data["Headline"] = headline_tag.get_text(strip=True) if headline_tag else ""
    
    about_tag = soup.select_one("#about ~ .display-flex") or soup.select_one("section.summary div.core-section-container__content") or soup.select_one(".description__text")
    data["About"] = about_tag.get_text(" ", strip=True)[:1000] if about_tag else ""

    skills = []
    try:
        skill_items = soup.select("ul.skills__list li") or soup.select(".skills-section ul li")
        for s in skill_items:
            skills.append(s.get_text(strip=True))
    except: pass
    
    if not skills:
        desc_lower = soup.get_text(" ").lower()
        common = ["python", "java", "sql", "react", "aws", "docker", "excel", "management", "sales", "communication"]
        for c in common:
            if c in desc_lower: skills.append(c.title())

    data["Skills"] = ", ".join(list(set(skills))[:15])

    projects = []
    try:
        proj_items = soup.select(".projects-documents ul li") or soup.select(".projects ul li")
        for p in proj_items:
            title = p.select_one("h3")
            if title: projects.append(title.get_text(strip=True))
    except: pass
    data["Projects"] = " | ".join(projects) if projects else "None Visible"

    exp_list = []
    try:
        exp_items = soup.select("ul.experience__list li") or soup.select("li.profile-section-card")
        for item in exp_items:
            role = item.select_one("h3") or item.select_one(".experience-item__title")
            comp = item.select_one("h4") or item.select_one(".experience-item__subtitle")
            if role and comp:
                exp_list.append(f"{role.get_text(strip=True)}")
    except: pass
    data["Experience_Summary"] = " | ".join(exp_list[:3])

    data["Source_URL"] = url
    data["Scraped_At"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    return pd.DataFrame([data])

# ------------- PLATFORM: LINKEDIN JOB ------------- #
def scrape_linkedin_job_selenium(url, li_at_cookie=""):
    st.toast("Connecting to LinkedIn Jobs...", icon="💼")
    
    is_search = False
    if not url.startswith("http"):
        is_search = True
        st.info("Input detected as Search Query. Performing Guest Job Search.")
        
        if "|" in url:
            keywords, location = url.split("|", 1)
        else:
            keywords = url
            location = "Worldwide"
            
        search_url = f"https://www.linkedin.com/jobs/search?keywords={keywords}&location={location}&f_TPR=&f_WT="
    else:
        search_url = url
        if "linkedin.com/jobs/search" in url or "linkedin.com/jobs/collections" in url:
            is_search = True

    data_list = []
    
    try:
        driver = get_driver()
        if not driver: return pd.DataFrame()
        
        if li_at_cookie and len(li_at_cookie) > 20:
            driver.get("https://www.linkedin.com")
            driver.add_cookie({
                "name": "li_at",
                "value": li_at_cookie,
                "domain": ".linkedin.com",
                "path": "/"
            })
        
        st.toast("Loading...", icon="🚀")
        driver.get(search_url)
        time.sleep(3)
        
        try:
            close_btn = driver.find_element(By.CSS_SELECTOR, "button[data-tracking-control-name='public_jobs_contextual-sign-in-modal_modal_dismiss']")
            if close_btn.is_displayed():
                close_btn.click()
                time.sleep(1)
        except:
            pass

        if is_search:
             st.toast("Scraping Job List...", icon="📜")
             for _ in range(3):
                 driver.execute_script("window.scrollTo(0, document.body.scrollHeight)")
                 time.sleep(1)
                 try:
                     more_btn = driver.find_element(By.CSS_SELECTOR, "button.infinite-scroller__show-more-button")
                     if more_btn.is_displayed(): more_btn.click()
                 except:
                     pass
             
             job_cards = driver.find_elements(By.CSS_SELECTOR, "ul.jobs-search__results-list li")
             if not job_cards:
                  job_cards = driver.find_elements(By.CSS_SELECTOR, "li.jobs-search-results__list-item")
             
             if not job_cards:
                 job_cards = driver.find_elements(By.CSS_SELECTOR, "div.base-search-card")
             
             if not job_cards:
                 job_links = driver.find_elements(By.CSS_SELECTOR, "a.base-card__full-link")
                 if job_links:
                     job_cards = [l.find_element(By.XPATH, "./../..") for l in job_links]

             st.info(f"Found {len(job_cards)} jobs.")
             
             links_to_scrape = []
             for card in job_cards[:5]: 
                 try:
                     title_el = card.find_elements(By.CSS_SELECTOR, "h3.base-search-card__title")
                     if not title_el: title_el = card.find_elements(By.CSS_SELECTOR, "h3")
                     
                     company_el = card.find_elements(By.CSS_SELECTOR, "h4.base-search-card__subtitle")
                     if not company_el: company_el = card.find_elements(By.CSS_SELECTOR, "h4")
                     
                     loc_el = card.find_elements(By.CSS_SELECTOR, "span.job-search-card__location")
                     link_el = card.find_elements(By.CSS_SELECTOR, "a.base-card__full-link")
                     
                     t = title_el[0].text.strip() if title_el else "Unknown"
                     c = company_el[0].text.strip() if company_el else ""
                     l = loc_el[0].text.strip() if loc_el else ""
                     href = link_el[0].get_attribute("href") if link_el else ""
                     
                     if href:
                         links_to_scrape.append({"Job Title": t, "Company": c, "Location": l, "Link": href})
                 except: 
                     pass
                     
             for job in links_to_scrape:
                 try:
                     st.toast(f"Analyzing: {job['Job Title']}", icon="🕵️")
                     driver.get(job['Link'])
                     time.sleep(2)
                     
                     soup = BeautifulSoup(driver.page_source, "html.parser")
                     
                     desc_el = soup.select_one("div.show-more-less-html__markup") or soup.select_one(".description__text")
                     job["Description"] = desc_el.get_text("\n", strip=True) if desc_el else "No Description"
                     
                     criteria_list = soup.select("ul.description__job-criteria-list li")
                     for li in criteria_list:
                         header = li.select_one("h3")
                         val = li.select_one("span")
                         if header and val:
                             key = header.get_text(strip=True)
                             value = val.get_text(strip=True)
                             job[key] = value
                             
                     data_list.append(job)
                     
                 except Exception as e:
                     job["Error"] = str(e)
                     data_list.append(job)
                     
        else:
            soup = BeautifulSoup(driver.page_source, "html.parser")
            
            title = soup.select_one("h1") or soup.select_one(".top-card-layout__title")
            title_txt = title.get_text(strip=True) if title else "Unknown"
            
            company = soup.select_one(".topcard__org-name-link") or soup.select_one(".top-card-layout__first-subline")
            company_txt = company.get_text(strip=True) if company else ""
            
            desc = soup.select_one("div.show-more-less-html__markup") or soup.select_one("#job-details")
            desc_txt = desc.get_text("\n", strip=True) if desc else ""
            
            criteria = {}
            criteria_list = soup.select("ul.description__job-criteria-list li")
            for li in criteria_list:
                 header = li.select_one("h3")
                 val = li.select_one("span")
                 if header and val:
                     criteria[header.get_text(strip=True)] = val.get_text(strip=True)

            row = {
                "Job Title": title_txt,
                "Company": company_txt,
                "Description": desc_txt[:2000], 
                "Source_URL": url,
            }
            row.update(criteria)
            data_list.append(row)

        driver.quit()
        
    except Exception as e:
        st.error(f"LinkedIn Job Error: {e}")
        return pd.DataFrame([{"Error": f"Job Access Failed: {e}"}])
        
    if not data_list:
        return pd.DataFrame([{"Error": "No jobs found."}])
        
    return pd.DataFrame(data_list)

# ------------- PLATFORM: LINKEDIN PEOPLE ------------- #
def scrape_linkedin_people_selenium(query, location, li_at_cookie, max_results=10):
    st.toast(f"Searching for: {query} in {location}", icon="👥")
    
    data = []
    
    if li_at_cookie and len(li_at_cookie) < 20:
        st.warning(f"⚠️ The cookie seems short. Attempting public search.")
        li_at_cookie = ""
        
    use_google_xray = not li_at_cookie
    
    if use_google_xray:
        st.info("Using X-Ray Search (Public Profiles).")
        search_query = f"site:linkedin.com/in/ \"{query}\" \"{location}\""
        search_url = f"https://www.google.com/search?q={search_query.replace(' ', '+')}"
    else:
        st.info("Using LinkedIn Internal Search.")
        search_url = f"https://www.linkedin.com/search/results/people/?keywords={query}%20{location}&origin=GLOBAL_SEARCH_HEADER"
    
    try:
        driver = get_driver()
        if not driver: return pd.DataFrame()
        
        if not use_google_xray:
             driver.get("https://www.linkedin.com")
             driver.add_cookie({"name": "li_at", "value": li_at_cookie, "domain": ".linkedin.com", "path": "/"})
            
        st.toast("Navigating to Search Results...", icon="🔍")
        try:
             driver.get(search_url)
        except Exception as e:
             driver.quit()
             return pd.DataFrame([{"Error": "Navigation Timeout"}])

        if use_google_xray:
            try:
                consents = driver.find_elements(By.XPATH, "//button[contains(., 'Accept all')]")
                if consents: consents[0].click()
            except: pass

        if not use_google_xray and ("authwall" in driver.current_url or "login" in driver.current_url):
             st.error("Login Failed! Cookie Invalid.")
             driver.quit()
             return pd.DataFrame([{"Error": "Invalid Cookie"}])
              
        time.sleep(3)
        
        profile_urls = []
        seen = set()
        
        if use_google_xray:
             if "detected unusual traffic" in driver.page_source:
                 st.warning("Google blocked. Rotating to Bing...")
                 try:
                     bing_query = f"site:linkedin.com/in/ {query} {location}"
                     driver.get(f"https://www.bing.com/search?q={bing_query}")
                     time.sleep(3)
                     
                     raw_links = []
                     raw_links.extend(driver.find_elements(By.CSS_SELECTOR, "li.b_algo h2 a"))
                     raw_links.extend(driver.find_elements(By.CSS_SELECTOR, "li.b_algo a"))
                 except: raw_links = []
             else:
                 raw_links = []
                 raw_links.extend(driver.find_elements(By.CSS_SELECTOR, "div.g a"))
                 raw_links.extend(driver.find_elements(By.TAG_NAME, "a"))
             
             for l in raw_links:
                 try:
                     href = l.get_attribute("href")
                     if href and "linkedin.com/in/" in href and not any(x in href for x in ["google", "bing", "duckduckgo"]):
                         if "?" in href: href = href.split("?")[0]
                         if href not in seen:
                             seen.add(href)
                             profile_urls.append(href)
                             if len(profile_urls) >= max_results: break
                 except: continue
        else:
            driver.execute_script("window.scrollTo(0, document.body.scrollHeight)")
            time.sleep(2)
            links = driver.find_elements(By.CSS_SELECTOR, "a.app-aware-link")
            for l in links:
                href = l.get_attribute("href")
                if href and "/in/" in href and "linkedin.com" not in href: 
                    href = "https://www.linkedin.com" + href.split("?")[0]
                if href and "/in/" in href and href not in seen:
                    seen.add(href)
                    profile_urls.append(href)
                    if len(profile_urls) >= max_results: break
        
        profile_urls = list(set(profile_urls))[:max_results]
        st.info(f"Found {len(profile_urls)} profiles. Deep scraping details...")
        
        for idx, p_url in enumerate(profile_urls):
            st.toast(f"Scraping Profile {idx+1}/{len(profile_urls)}...", icon="👤")
            try:
                driver.get(p_url)
                time.sleep(5)
                
                # ... same deep scrape logic as before ...
                # For brevity ensuring robust fallbacks
                
                # Check for Authwall
                if "authwall" in driver.current_url:
                    data.append({"Name": "Authwall Block", "Source_Profile": p_url})
                    continue

                p_soup = BeautifulSoup(driver.page_source, "html.parser")
                page_text = p_soup.get_text(" ", strip=True)
                
                # JSON-LD
                json_data = {}
                try:
                    scripts = p_soup.find_all("script", type="application/ld+json")
                    for s in scripts:
                        js = json.loads(s.string)
                        if js.get("@type") == "Person":
                            json_data = js; break
                except: pass

                name = json_data.get("name") or "LinkedIn Member"
                if name == "LinkedIn Member":
                    name_tag = p_soup.select_one("h1") or p_soup.select_one(".top-card-layout__title")
                    if name_tag: name = name_tag.get_text(strip=True)

                role = json_data.get("jobTitle") or ""
                if not role:
                    headline_tag = p_soup.select_one(".text-body-medium") or p_soup.select_one(".top-card-layout__headline")
                    if headline_tag: role = headline_tag.get_text(strip=True)

                loc = json_data.get("address", {}).get("addressLocality", "")

                emails = re.findall(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", driver.page_source)
                email = emails[0] if emails else "Not Found"
                
                phones = re.findall(r"(\+?\d{1,3}[-.\s]?\d{10})", page_text)
                phone = phones[0] if phones else "Not Found"

                data.append({
                    "Name": name,
                    "Job Role": role,
                    "Location": loc,
                    "Email": email, 
                    "Phone_Number": phone,
                    "Source_Profile": p_url
                })
                
            except Exception as p_err:
                continue
                
        driver.quit()
        
    except Exception as e:
        st.error(f"Error: {e}")
        return pd.DataFrame([{"Error": str(e)}])
        
    if not data:
        return pd.DataFrame([{"Error": "No profiles found."}])
    return pd.DataFrame(data)

# ------------- PLATFORM: INSTAGRAM ------------- #
def scrape_instagram_selenium(url, session_id):
    st.toast("Connecting to Instagram...", icon="📸")
    data = []
    try:
        driver = get_driver()
        if not driver: return pd.DataFrame()
        
        driver.get("https://www.instagram.com")
        driver.add_cookie({"name": "sessionid", "value": session_id, "domain": ".instagram.com", "path": "/"})
        driver.get(url)
        time.sleep(4)
        
        # ... existing implementation ...
        driver.quit()
    except Exception as e:
        return pd.DataFrame([{"Error": str(e)}])
    return pd.DataFrame(data)

# ------------- PLATFORM: INDEED ------------- #
def scrape_indeed_selenium(url):
    st.toast("Accessing Indeed...", icon="💼")
    data = []
    try:
        driver = get_driver()
        if not driver: return pd.DataFrame()
        
        driver.get(url)
        time.sleep(5)
        
        cards = driver.find_elements(By.CSS_SELECTOR, ".job_seen_beacon")
        for card in cards:
            try:
                title = card.find_element(By.CSS_SELECTOR, "h2").text
                comp = card.find_element(By.CSS_SELECTOR, "span[data-testid='company-name']").text
                data.append({"Title": title, "Company": comp})
            except: continue
        driver.quit()
    except Exception as e:
        return pd.DataFrame([{"Error": str(e)}])
    return pd.DataFrame(data)

# ------------- PLATFORM: NAUKRI PEOPLE (ROBUST) ------------- #
def scrape_naukri_people_selenium(query, location, max_results=50):
    """
    Scrapes Naukri profiles.
    STRATEGY 1: Direct URL Construction (Primary).
    STRATEGY 2: Search Engine Failover (Yahoo -> DDG -> Google).
    """
    st.toast(f"Searching Naukri Recruiters: {query} in {location}", icon="🔍")
    
    driver = get_driver()
    if not driver: return pd.DataFrame()

    all_data = []
    unique_urls = set()
    
    def clean_slug(s):
        return s.lower().strip().replace(" ", "-")

    # --- STRATEGY 1: DIRECT ACCESS ---
    slug_q = clean_slug(query)
    slug_l = clean_slug(location)
    
    # Unified list including Direct
    # Priority: Direct -> Yahoo -> DDG -> Google
    sources = [
        {"name": "direct", "url": f"https://www.naukri.com/recruiters/{slug_q}-recruiters-in-{slug_l}"},
        {"name": "direct_alt", "url": f"https://www.naukri.com/recruiters/{slug_q}-recruiters"},
        {"name": "yahoo", "url": f"https://search.yahoo.com/search?p=site:naukri.com/recruiters \"{query}\" \"{location}\""},
        {"name": "duckduckgo", "url": f"https://duckduckgo.com/?q=site:naukri.com/recruiters \"{query}\" \"{location}\"&ia=web"},
        {"name": "google", "url": f"https://www.google.com/search?q=site:naukri.com/recruiters \"{query}\" \"{location}\""}
    ]
    
    active_source = None
    
    # 1. FIND WORKING SOURCE
    for src in sources:
        st.toast(f"Trying Source: {src['name'].upper()}...", icon="🚀")
        try:
             driver.get(src['url'])
             time.sleep(3)
             
             # Check for Captcha/Block
             if "captcha" in driver.page_source.lower() or "unusual traffic" in driver.page_source.lower():
                 st.warning(f"{src['name']} blocked.")
                 continue
                 
             if src['name'].startswith("direct"):
                 if "404" in driver.title or "Page Not Found" in driver.title:
                     continue
                 # Check if listings exist
                 if len(driver.find_elements(By.TAG_NAME, "a")) > 20: 
                     active_source = src
                     break
             else:
                 # Check if search results exist
                 found_link = False
                 anchors = driver.find_elements(By.TAG_NAME, "a")
                 for a in anchors:
                     if "naukri.com" in (a.get_attribute("href") or ""):
                         found_link = True; break
                 if found_link:
                     active_source = src
                     break
        except: continue
        
    if not active_source:
        st.error("All sources failed/blocked.")
        return pd.DataFrame()
        
    st.info(f"Using Source: {active_source['name'].upper()}")
    
    # 2. SCRAPE LOOP
    pages = (max_results // 10) + 2
    current_count = 0
    
    for page in range(pages):
        if current_count >= max_results: break
        
        st.caption(f"Scraping Page {page+1}/{pages}...")
        
        # Paginate
        if page > 0:
            if active_source["name"].startswith("direct"):
                driver.get(f"{active_source['url']}?page={page+1}")
            elif active_source["name"] == "yahoo":
                b = (page * 10) + 1
                driver.get(f"{active_source['url']}&b={b}")
            elif active_source["name"] == "duckduckgo":
                driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
                time.sleep(2)
            elif active_source["name"] == "google":
                driver.get(f"{active_source['url']}&start={page*10}")
            time.sleep(3)
            
        # Extract
        links = []
        try:
            anchors = driver.find_elements(By.TAG_NAME, "a")
            for a in anchors:
                h = a.get_attribute("href")
                if h:
                    h = unquote(h)
                    if "uddg=" in h: h = unquote(h.split("uddg=")[1].split("&")[0])
                    if "naukri.com" in h and ("recruiters" in h or "/in/" in h):
                        links.append(h)
        except: pass
        
        # Process
        new_on_page = 0
        for link in list(set(links)):
            if current_count >= max_results: break
            if link in unique_urls: continue
            
            # Filter junk
            if any(x in link for x in ["login", "register", "job-listings"]): continue
            
            unique_urls.add(link)
            try:
                driver.get(link)
                time.sleep(1)
                soup = BeautifulSoup(driver.page_source, "html.parser")
                
                d = {"Source": "Naukri", "Profile_URL": link}
                
                name = soup.select_one("h1.fl") or soup.select_one("h1")
                d["Name"] = name.get_text(strip=True) if name else "Unknown"
                
                role = soup.select_one(".designation")
                d["Job Role"] = role.get_text(strip=True) if role else ""
                
                comp = soup.select_one("a.org")
                d["Company"] = comp.get_text(strip=True) if comp else ""
                
                txt = soup.get_text(" ", strip=True)
                emails = re.findall(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", txt)
                d["Email"] = emails[0] if emails else "Hidden"
                
                all_data.append(d)
                current_count += 1
                new_on_page += 1
            except: continue
            
        if new_on_page == 0 and page > 0 and active_source["name"] != "duckduckgo":
             break
             
    driver.quit()
    st.success(f"Collected {len(all_data)} profiles.")
    return pd.DataFrame(all_data)

# ------------- PLATFORM: LINKEDIN PEOPLE (APIFY) ------------- #
from apify_client import ApifyClient

def scrape_linkedin_people_apify(query, location, api_token, actor_id="rocky/linkedin-people-finder", max_results=50):
    """
    Scrapes LinkedIn profiles using a user-specified Apify Actor.
    Default: 'rocky/linkedin-people-finder'
    """
    st.toast(f"Contacting Apify Actor ({actor_id})...", icon="☁️")
    
    if not api_token:
        st.error("Apify API Token is missing.")
        return pd.DataFrame()
        
    try:
        client = ApifyClient(api_token)
        
        # Prepare inputs for the actor
        # Most LinkedIn People Scraper actors accept 'keywords' or 'queries'
        run_input = {
            "keywords": f"{query} {location}",
            "limit": max_results,
            "maxRequestRetries": 1,
        }
        
        st.info(f"Starting Actor {actor_id}... (This may take a minute)")
        
        # Run the actor
        run = client.actor(actor_id).call(run_input=run_input)
        
        if not run:
            st.error("Actor run failed to start.")
            return pd.DataFrame()
            
        st.success(f"Run Finished! Fetching results from Dataset: {run['defaultDatasetId']}")
        
        # Fetch results
        dataset_items = client.dataset(run["defaultDatasetId"]).list_items().items
        
        # Parse items (Generic mapping attempt)
        data = []
        for item in dataset_items:
            # Try to handle various schema formats (rocky vs curious_programmer vs others)
            
            # Name
            name = item.get("fullName") or item.get("title") or item.get("name") or "Unknown"
            
            # Role
            role = item.get("occupation") or item.get("subTitle") or item.get("jobTitle") or item.get("headline") or ""
            
            # Company
            comp = item.get("companyName") or item.get("company") or item.get("currentCompany") or ""
            
            # Location
            loc = item.get("location") or item.get("city") or ""
            
            # URL
            url = item.get("profileUrl") or item.get("url") or item.get("publicIdentifier") or ""
            
            # Contact
            email = item.get("email") or "Hidden"
            phone = item.get("phone") or "Hidden"
            
            # Skills
            skills_raw = item.get("skills", [])
            if isinstance(skills_raw, list):
                 skills = ", ".join([str(s) for s in skills_raw[:10]])
            else:
                 skills = str(skills_raw)

            row = {
                "Name": name, "Job Role": role, "Company": comp, "Location": loc,
                "Profile_URL": url, "Email": email, "Phone": phone, "Skills": skills,
                "Source": f"Apify ({actor_id})"
            }
            data.append(row)
            
        if not data:
            st.warning("Actor completed but returned no results. Check inputs or credits.")
            return pd.DataFrame()
            
        return pd.DataFrame(data)
        
    except Exception as e:
        st.error(f"Apify Error: {e}")
        return pd.DataFrame([{"Error": str(e)}])

# ------------- PLATFORM: LINKEDIN JOBS (APIFY) ------------- #
def scrape_linkedin_jobs_apify(query, location, api_token, actor_id="bebity/linkedin-jobs-scraper", max_results=20):
    """
    Scrapes LinkedIn Jobs using Apify Actor (Schema for bebity/linkedin-jobs-scraper and others).
    """
    # Sanitize inputs
    query = query.strip()
    location = location.strip()
    
    st.toast(f"Contacting Apify Jobs ({actor_id}): {query} @ {location}", icon="💼")
    
    if not api_token:
        st.error("Apify API Token is missing.")
        return pd.DataFrame()
        
    try:
        client = ApifyClient(api_token)
        
        # Prepare inputs for the job scraper (bebity schema)
        # We provide multiple fields to maximize compatibility with different actor versions
        run_input = {
            "queries": [
                {
                    "tag": "job_search",
                    "query": query,
                    "location": location,
                    # Some actors prefer 'locations' as list
                    "locations": [location] 
                }
            ],
            "limitPerQuery": max_results,
            # Common root level parameters for other actors (fallback)
            "location": location,
            "keyword": query,
            "maxItems": max_results,
            "maxRequestRetries": 1,
        }
        
        # Display the interpreted location to the user
        st.info(f"Actor: {actor_id} | Query: {query} | Location: {location}")
        
        # Run
        run = client.actor(actor_id).call(run_input=run_input)
        
        if not run:
            st.error("Actor run failed to start.")
            return pd.DataFrame()
            
        st.success(f"Run Finished! Fetching results from Dataset: {run['defaultDatasetId']}")
        
        # Fetch results
        dataset_items = client.dataset(run["defaultDatasetId"]).list_items().items
        
        # Parse items
        data = []
        for item in dataset_items:
            # Handle different field names
            title = item.get("title") or item.get("jobTitle") or item.get("position") or "Unknown"
            company = item.get("companyName") or item.get("company") or item.get("company_name") or ""
            
            # Location check
            loc = item.get("location") or item.get("jobLocation") or item.get("formattedLocation") or ""
            
            # Date
            date = item.get("date") or item.get("postedDate") or item.get("postedAt") or ""
            
            # URL
            url = item.get("jobUrl") or item.get("url") or item.get("applyUrl") or item.get("link") or ""
            
            row = {
                "Job Title": title,
                "Company": company,
                "Location": loc,
                "Date Posted": date,
                "Job URL": url[:200], # truncate long urls
                "Applicants": item.get("applicants") or "N/A",
                "Source": f"Apify Jobs ({actor_id})"
            }
            data.append(row)
            
        if not data:
            st.warning("Actor completed but returned no results. Verify 'Actor ID' and 'Apify Token'.")
            return pd.DataFrame()
            
        return pd.DataFrame(data)
        
    except Exception as e:
        st.error(f"Apify Error: {e}")
        return pd.DataFrame([{"Error": str(e)}])

# ------------- PLATFORM: LINKEDIN PROFILE (APIFY) ------------- #
def scrape_linkedin_profile_apify(urls, api_token, actor_id="dev_fusion/Linkedin-Profile-Scraper"):
    """
    Scrapes specific LinkedIn profiles using Apify Actor (dev_fusion/Linkedin-Profile-Scraper).
    """
    st.toast(f"Contacting Apify Actor ({actor_id})...", icon="☁️")
    
    if not api_token:
        st.error("Apify API Token is missing.")
        return pd.DataFrame()
        
    try:
        client = ApifyClient(api_token)
        
        # Prepare inputs
        # The actor expects "profileUrls" as a list
        run_input = {
            "profileUrls": urls,
        }
        
        st.info(f"Starting Actor {actor_id} for {len(urls)} profiles...")
        
        # Run
        run = client.actor(actor_id).call(run_input=run_input)
        
        if not run:
            st.error("Actor run failed to start.")
            return pd.DataFrame()
            
        st.success(f"Run Finished! Fetching results from Dataset: {run['defaultDatasetId']}")
        
        # Fetch results
        dataset_items = client.dataset(run["defaultDatasetId"]).list_items().items
        
        data = []
        for item in dataset_items:
            # Safety for nested fields
            edus = item.get('educations', [])
            first_edu = edus[0] if edus and isinstance(edus, list) else {}
            
            # Education mappings observed: title=School, subtitle=Degree+Field
            college = first_edu.get('title', '')
            degree_subtitle = first_edu.get('subtitle', '')
            
            # Simple heuristic to split degree and major if possible
            # e.g. "Bachelor of Technology - BTech, Artificial Intelligence"
            degree = degree_subtitle
            dept = ""
            if "," in degree_subtitle:
                parts = degree_subtitle.split(",", 1)
                degree = parts[0].strip()
                dept = parts[1].strip()
            
            # Extract Year safely
            passed_out = ""
            try:
                # period: { startedOn: {year: ...}, endedOn: {year: ...} }
                # OR period: { startedOn: null, endedOn: null }
                p = first_edu.get('period', {})
                if p and isinstance(p, dict):
                    end = p.get('endedOn')
                    if end and isinstance(end, dict):
                        passed_out = end.get('year', '')
            except: pass
            
            # Location Mapping
            loc = item.get('addressWithoutCountry') or item.get('addressWithCountry') or item.get('locationName') or ""
            
            row = {
                "Name": item.get('fullName') or f"{item.get('firstName', '')} {item.get('lastName', '')}".strip(),
                "Contact": item.get('mobileNumber', '') or item.get('phone', '') or "N/A",
                "Email": item.get('email', '') or "N/A",
                "Job Title": item.get('jobTitle', ''),
                "Company": item.get('companyName', ''),
                "Industry": item.get('companyIndustry', ''),
                "Degree": degree,
                "Department": dept,
                "College": college,
                "Location": loc,
                "Passed Out": passed_out,
                "File Name": item.get('publicIdentifier', '') or urls[0]
            }
            
            data.append(row)
            
        if not data:
             st.warning("Actor completed but returned no results.")
             return pd.DataFrame()
             
        return pd.DataFrame(data)

    except Exception as e:
        st.error(f"Apify Error: {e}")
        return pd.DataFrame([{"Error": str(e)}])

# ------------- PLATFORM: LINKEDIN SEARCH (HARVEST API) ------------- #
def scrape_linkedin_search_harvest(query, location, api_token, search_actor_id="harvestapi/linkedin-profile-search", max_results=20):
    """
    Two-step Scraper:
    1. Search using HarvestAPI to get Profile URLs.
    2. Scrape detailed data using DevFusion Profile Scraper.
    """
    st.toast(f"Step 1: Searching '{query}' via HarvestAPI...", icon="🔍")
    
    if not api_token:
        st.error("Apify API Token is missing.")
        return pd.DataFrame()
        
    try:
        client = ApifyClient(api_token)
        
        # 1. SEARCH STEP
        run_input = {
            "searchQuery": query,
            "locations": [location] if location else ["india"],
            "maxItems": max_results,
            "profileScraperMode": "Short", 
            "autoQuerySegmentation": False,
        }
        
        st.info(f"Step 1/2: Searching for '{query}' in '{location or 'Global'}'...")
        run = client.actor(search_actor_id).call(run_input=run_input)
        
        if not run:
            st.error("Search run failed to start.")
            return pd.DataFrame()
            
        # Fetch Search Results
        dataset_items = client.dataset(run["defaultDatasetId"]).list_items().items
        
        if not dataset_items:
            st.warning("Search completed but returned no profiles.")
            return pd.DataFrame()
            
        # Extract URLs
        profile_urls = []
        for item in dataset_items:
            url = item.get("linkedinUrl") or item.get("publicIdentifier")
            if url:
                # Ensure it's a full URL
                if not url.startswith("http"):
                    url = f"https://www.linkedin.com/in/{url}"
                profile_urls.append(url)
        
        profile_urls = list(set(profile_urls)) # Dedup
        
        if not profile_urls:
            st.warning("No valid profile URLs found in search results.")
            return pd.DataFrame()
            
        st.success(f"Found {len(profile_urls)} profiles. Step 2/2: Scraping Details...")
        
        # 2. DETAIL SCRAPE STEP (Using DevFusion)
        # We reuse the existing robust profile scraper function
        # Force the actor_id to the one we know works for details: dev_fusion/Linkedin-Profile-Scraper
        detail_actor_id = "dev_fusion/Linkedin-Profile-Scraper"
        
        df_details = scrape_linkedin_profile_apify(profile_urls, api_token, detail_actor_id)
        
        return df_details

    except Exception as e:
        st.error(f"Apify Error: {e}")
        return pd.DataFrame([{"Error": str(e)}])

# ------------- PLATFORM: TIMESJOBS PEOPLE ------------- #
# (Existing TimesJobs generic scraper starts here...)
# ...

# ... inside Streamlit Sidebar ...
# Add "LinkedIn Search (Harvest)" to options
# ...

# ... inside Main Area ...
# Add Inputs and Call Logic
    """
    Scrapes TimesJobs Candidate profiles via Yahoo/DDG/Google X-Ray search.
    Targeting 'site:timesjobs.com/candidate'
    """
    st.toast(f"Searching TimesJobs Candidates: {query} in {location}", icon="🔍")
    
    driver = get_driver()
    if not driver: return pd.DataFrame()

    all_data = []
    unique_urls = set()
    
    # 1. DEFINE SOURCES
    base_query = f'site:timesjobs.com/candidate "{query}" "{location}"'
    
    sources = [
        {"name": "yahoo", "url": f"https://search.yahoo.com/search?p={base_query.replace(' ', '+')}"},
        {"name": "duckduckgo", "url": f"https://duckduckgo.com/?q={base_query.replace(' ', '+')}&ia=web"},
        {"name": "google", "url": f"https://www.google.com/search?q={base_query.replace(' ', '+')}"}
    ]
    
    active_source = None
    
    # 2. FIND WORKING SOURCE
    for src in sources:
        st.toast(f"Trying Source: {src['name'].upper()}...", icon="🚀")
        try:
             driver.get(src['url'])
             time.sleep(3)
             
             if "captcha" in driver.page_source.lower() or "unusual traffic" in driver.page_source.lower():
                 st.warning(f"{src['name']} blocked.")
                 continue
            
             # Check for links
             found_link = False
             anchors = driver.find_elements(By.TAG_NAME, "a")
             for a in anchors:
                 h = a.get_attribute("href")
                 if h and "timesjobs.com/candidate" in h:
                     found_link = True; break
             
             if found_link:
                 active_source = src
                 break
        except: continue
        
    if not active_source:
        st.error("All sources failed/blocked for TimesJobs.")
        return pd.DataFrame()
        
    st.info(f"Using Source: {active_source['name'].upper()}")

    # 3. SCRAPE LOOP
    pages = (max_results // 10) + 2
    current_count = 0
    
    for page in range(pages):
        if current_count >= max_results: break
        
        st.caption(f"Scraping Page {page+1}/{pages}...")
        
        # Paginate
        if page > 0:
            if active_source["name"] == "yahoo":
                b = (page * 10) + 1
                driver.get(f"{active_source['url']}&b={b}")
            elif active_source["name"] == "duckduckgo":
                driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
                time.sleep(2)
            elif active_source["name"] == "google":
                driver.get(f"{active_source['url']}&start={page*10}")
            time.sleep(3)
            
        # Extract Links
        links = []
        try:
            anchors = driver.find_elements(By.TAG_NAME, "a")
            for a in anchors:
                h = a.get_attribute("href")
                if h:
                    h = unquote(h)
                    if "uddg=" in h: h = unquote(h.split("uddg=")[1].split("&")[0])
                    if "timesjobs.com/candidate" in h:
                        links.append(h)
        except: pass
        
        links = list(set(links))
        
        # Process Profiles
        new_on_page = 0
        for link in links:
            if current_count >= max_results: break
            if link in unique_urls: continue
            
            unique_urls.add(link)
            try:
                driver.get(link)
                time.sleep(2)
                
                soup = BeautifulSoup(driver.page_source, "html.parser")
                text_content = soup.get_text(" ", strip=True)
                
                d = {"Source": "TimesJobs", "Profile_URL": link}
                
                # Name
                name = soup.select_one("span.docName") or soup.select_one("h1")
                d["Name"] = name.get_text(strip=True) if name else "Unknown"
                
                # Role / Headline
                role = soup.select_one(".desig") or soup.select_one("h2")
                d["Job Role"] = role.get_text(strip=True) if role else ""
                
                # Company extraction
                comp_match = re.search(r"at\s+([A-Za-z0-9\s]+)", d["Job Role"])
                d["Company"] = comp_match.group(1) if comp_match else "Hidden/Not Listed"
                
                # Location
                loc = soup.select_one(".loc-icon") or soup.select_one("span.loc")
                d["Location"] = loc.get_text(strip=True) if loc else ""
                
                # Experience
                exp = soup.select_one(".exp-icon") or soup.select_one("span.exp")
                d["Experience"] = exp.get_text(strip=True) if exp else ""

                # Skills
                skills = []
                for s in soup.select(".keyskills span") or soup.select(".skill-list li"):
                    skills.append(s.get_text(strip=True))
                d["Skills"] = ", ".join(skills[:15])
                
                # Contact
                emails = re.findall(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", text_content)
                d["Email"] = emails[0] if emails else "Hidden"
                phones = re.findall(r"(\+?\d{1,3}[-.\s]?\d{10})", text_content)
                d["Phone"] = phones[0] if phones else "Hidden"
                
                all_data.append(d)
                current_count += 1
                new_on_page += 1
                
            except: continue
            
        if new_on_page == 0:
            if page > 0 and active_source["name"] != "duckduckgo": break
            
    driver.quit()
    st.success(f"Collected {len(all_data)} profiles from TimesJobs.")
    return pd.DataFrame(all_data)

# ------------- PLATFORM: GOOGLE MAPS ------------- #
def scrape_google_maps_selenium(category, location, max_results=1000):
   # ... simplified placeholder for length ...
   return pd.DataFrame()

# ------------- UI ------------- #
st.set_page_config(page_title="Universal Scraper", layout="wide")
st.title("🕷️ Universal AI Web Scraper 2.0")

with st.sidebar:
    st.header("1. Platform Selection")
    platform = st.selectbox("Choose Platform", 
        ["Generic Website", "Google Maps (Business)", "LinkedIn People Search", 
         "Naukri People Search", "TimesJobs People Search", "LinkedIn People (Apify)", 
         "LinkedIn Jobs (Apify)", "LinkedIn Profile (Apify)", "LinkedIn People Search (Harvest)",
         "YouTube Video", "LinkedIn Profile", "LinkedIn Job", "Instagram", "Indeed Job Search"]
    )
    
    st.header("2. Google Sheets Setup")
    uploaded_file = st.file_uploader("Drop Key File", type=["json", "csv"])
    client = None
    if uploaded_file:
         # connection logic
         pass

col1, col2 = st.columns([2, 1])
with col1:
    batch_mode = st.checkbox("Enable Batch Mode")
    if batch_mode:
        urls = st.text_area("URLs").split("\n")
    else:
        if platform == "Naukri People Search":
            n_role = st.text_input("Role", "Java Developer")
            n_loc = st.text_input("Location", "Bangalore")
            n_limit = st.number_input("Count", 10, 500, 50)
            urls = [f"{n_role}|{n_loc}|{n_limit}"]
        elif platform == "TimesJobs People Search":
            t_role = st.text_input("Job Role", "Python Developer")
    # Hide Query for Profile Scrapers
    if platform not in ["Generic Website", "Google Maps (Business)", "LinkedIn Profile", "LinkedIn Profile (Apify)", "Instagram", "YouTube Video"]:
         query = st.text_input("Search Query (e.g. 'Software Engineer')")
    else:
         query = ""

with col2:
    if platform in ["Google Maps (Business)", "LinkedIn People Search", "LinkedIn Jobs (Apify)", "Indeed Job Search", "Naukri People Search", "TimesJobs People Search", "LinkedIn People Search (Harvest)"]:
        location = st.text_input("Location (e.g. 'San Francisco')")
    else:
        location = ""
        
# API Token for Apify
api_token = ""
actor_id = ""
if "Apify" in platform or "Harvest" in platform:
    api_token = st.text_input("Apify API Token", value="apify_api_VNmL4XQXmHtpOhhfeG800jSYNGU5402o5dsk", type="password")
    if platform == "LinkedIn Profile (Apify)":
        actor_id = st.text_input("Actor ID", value="dev_fusion/Linkedin-Profile-Scraper")
    elif platform == "LinkedIn People Search (Harvest)":
        actor_id = st.text_input("Actor ID", value="harvestapi/linkedin-profile-search")
    elif platform == "LinkedIn Jobs (Apify)": # This was missing in the original snippet, assuming it should be here
        actor_id = st.text_input("Actor ID", value="bebity/linkedin-jobs-scraper")
    else: # Default for other Apify platforms if not explicitly handled
        actor_id = st.text_input("Actor ID", value="rocky/linkedin-people-finder") # Default for LinkedIn People (Apify) if not explicitly handled

# Main Area Inputs
st.header(f"{platform} Scraper")

# Global containers
df = pd.DataFrame()

# 1. HARVEST SEARCH
if platform == "LinkedIn People Search (Harvest)":
     st.info("Uses HarvestAPI to search for profiles matching Query + Location.")
     limit = st.slider("Max Results", 10, 100, 20)
     
     if st.button("Start Scraping"):
         if query and api_token:
             with st.spinner(f"Scraping LinkedIn Search via HarvestAPI..."):
                 df = scrape_linkedin_search_harvest(query, location, api_token, actor_id, limit)
                 if not df.empty:
                     st.dataframe(df)
                     csv = df.to_csv(index=False).encode('utf-8')
                     st_filename = f"linkedin_harvest_{query.strip()}.csv".replace(" ", "_")
                     st.download_button("Download CSV", csv, st_filename, "text/csv")
         else:
             st.error("Please enter a Search Query and API Token.")

# 2. APIFY PROFILE SCRAPER
elif platform == "LinkedIn Profile (Apify)":
    input_method = st.radio("Input Method", ["Single URL", "Batch URLs (Newline Separated)"])
    if input_method == "Batch URLs (Newline Separated)":
        batch_urls = st.text_area("Paste LinkedIn Profile URLs (one per line)")
        if batch_urls:
            urls = [u.strip() for u in batch_urls.split('\n') if u.strip()]
    else:
        single_url = st.text_input("LinkedIn Profile URL", "www.linkedin.com/in/williamhgates")
        if single_url:
            urls = [single_url]

    if st.button("Start Scraping"):
        if urls and api_token:
            with st.spinner("Scraping Profiles via Apify..."):
                 df = scrape_linkedin_profile_apify(urls, api_token, actor_id)
                 if not df.empty:
                    st.dataframe(df)
                    csv = df.to_csv(index=False).encode('utf-8')
                    st.download_button("Download CSV", csv, "linkedin_profiles_apify.csv", "text/csv")
        else:
            st.error("Please provide URLs and API Token.")

# 3. OTHER PLATFORMS (Selenium / Generic)
else:
    # Standard URL/Input Logic for Non-Apify
    colA, colB = st.columns([3, 1])
    with colA:
         if platform == "Generic Website":
             urls = [st.text_input("Website URL")]
         elif platform in ["LinkedIn People Search (Selenium)", "Naukri People Search", "TimesJobs People Search", "LinkedIn Jobs (Selenium)", "Indeed Jobs"]:
             # Non-Apify Search Scrapers
             limit = st.number_input("Count", 10, 500, 50)
             urls = [f"SEARCH|{query}|{location}|{limit}"] 
             
         elif platform in ["LinkedIn People (Apify)", "LinkedIn Jobs (Apify)"]:
             # Legacy Apify Search Scrapers
             # Needs: Query|Location|Token|Actor|Limit
             limit = st.number_input("Count", 10, 100, 20)
             if not actor_id: actor_id = "rocky/linkedin-people-finder" if "People" in platform else "bebity/linkedin-jobs-scraper"
             urls = [f"{query}|{location}|{api_token}|{actor_id}|{limit}"]
             
         else:
             batch_mode = st.checkbox("Enable Batch Mode")
             if batch_mode:
                 urls = st.text_area("URLs (one per line)").split("\n")
             else:
                 urls = [st.text_input("URL")]


    # Main Scrape Button (Standard)
    # This button triggers the loop below for standard platforms


if st.button("Start Scraping", type="primary"):
    all_res = pd.DataFrame()
    for u in urls:
        if platform == "Naukri People Search":
            parts = u.split("|")
            df = scrape_naukri_people_selenium(parts[0], parts[1], int(parts[2]))
            st.dataframe(df)
        elif platform == "TimesJobs People Search":
            parts = u.split("|")
            df = scrape_timesjobs_people_selenium(parts[0], parts[1], int(parts[2]))
            st.dataframe(df)
        elif platform == "LinkedIn People (Apify)":
            parts = u.split("|")
            # Query, Location, Token, Actor, Limit
            df = scrape_linkedin_people_apify(parts[0], parts[1], parts[2], parts[3], int(parts[4]))
            st.dataframe(df)
        elif platform == "LinkedIn Jobs (Apify)":
            parts = u.split("|")
            # Query, Location, Token, Actor, Limit
            df = scrape_linkedin_jobs_apify(parts[0], parts[1], parts[2], parts[3], int(parts[4]))
            st.dataframe(df)
        elif platform == "LinkedIn Profile (Apify)":
            parts = u.split("|")
            # Structure: packed_urls|api_key|api_actor
            # But packed_urls might contain |, so we should split from right or handle carefully.
            # Actually we used delimiter "|||" for urls.
            # Let's split by pipe but we need to be careful. 
            # The encoding in UI was: f"{packed_urls}|{api_key}|{api_actor}"
            
            # Robust split:
            # api_actor is last, api_key is second last.
            
            p = u.rsplit("|", 2)
            if len(p) == 3:
                p_urls_str = p[0]
                p_key = p[1]
                p_actor = p[2]
                
                profile_list = p_urls_str.split("|||")
                df = scrape_linkedin_profile_apify(profile_list, p_key, p_actor)
                st.dataframe(df)
            else:
                st.error("Invalid URL/Config format.")


