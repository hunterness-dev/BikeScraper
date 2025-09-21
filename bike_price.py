"""
Bike Price Scraper
MIT License
Copyright (c) 2025

An asynchronous web scraper for collecting and analyzing bike price data.
"""

import asyncio
import aiohttp
import pandas as pd
from bs4 import BeautifulSoup
from fake_useragent import UserAgent
import random
import time
from concurrent.futures import ThreadPoolExecutor
from typing import List, Dict, Any
import logging
import os
from datetime import datetime

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('bike_scraper.log'),
        logging.StreamHandler()
    ]
)

class AmazonScraper:
    def __init__(self, num_workers: int = 10, num_agents: int = 10):
        self.num_workers = num_workers
        self.num_agents = num_agents
        self.user_agents = [UserAgent().random for _ in range(num_agents)]
        self.results: List[Dict[str, Any]] = []
        
        # Configure base settings
        self.base_url = "https://www.amazon.com"
        self.search_url = f"{self.base_url}/s"
        self.output_file = "bike_data.xlsx"
        
        # Configure request headers
        self.headers_list = [
            {
                'User-Agent': ua,
                'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
                'Accept-Language': 'en-US,en;q=0.5',
                'Connection': 'keep-alive',
            } for ua in self.user_agents
        ]

    async def get_proxy(self) -> str:
        """Get a random proxy from a proxy service (implement your own proxy logic)"""
        # This is a placeholder - implement your own proxy rotation logic
        proxies = [
            None,  # Direct connection
            # Add your proxies here
            # 'http://proxy1.example.com:8080',
            # 'http://proxy2.example.com:8080',
        ]
        return random.choice(proxies)

    def get_random_headers(self) -> dict:
        """Get random headers to avoid detection"""
        headers = random.choice(self.headers_list).copy()
        # Add random cookies for better first-time visit handling
        headers['Cookie'] = f'session-id={random.randint(1000000, 9999999)}; session-token={random.randint(1000000, 9999999)}'
        return headers

    async def handle_start_shopping(self, session: aiohttp.ClientSession, html: str) -> str:
        """Handle the 'Start Shopping' page if encountered"""
        soup = BeautifulSoup(html, 'html.parser')
        
        # Check for various first-time visit scenarios
        selectors = [
            'input[type="submit"][value*="Start"]',  # Start Shopping button
            'input[type="submit"][value*="Continue"]',  # Continue button
            'a[href*="ref=gw_start_shopping"]',  # Start shopping link
            'form#glow-toaster-form',  # Location form
            'input[name="glowDoneButton"]'  # Location confirmation
        ]
        
        for selector in selectors:
            element = soup.select_one(selector)
            if element:
                form = element.find_parent('form')
                if form:
                    action_url = form.get('action', '')
                    if not action_url.startswith('http'):
                        action_url = self.base_url + (action_url if action_url.startswith('/') else '/' + action_url)
                    
                    # Prepare form data
                    form_data = {}
                    for input_field in form.find_all('input'):
                        name = input_field.get('name')
                        value = input_field.get('value')
                        if name:
                            form_data[name] = value if value else ''
                    
                    # Submit the form
                    try:
                        headers = self.get_random_headers()
                        headers['Referer'] = self.base_url
                        async with session.post(action_url, headers=headers, data=form_data) as response:
                            return await response.text()
                    except Exception as e:
                        logging.error(f"Error handling start shopping: {str(e)}")
                elif element.name == 'a':  # Handle link clicks
                    try:
                        href = element['href']
                        if not href.startswith('http'):
                            href = self.base_url + (href if href.startswith('/') else '/' + href)
                        headers = self.get_random_headers()
                        async with session.get(href, headers=headers) as response:
                            return await response.text()
                    except Exception as e:
                        logging.error(f"Error following link: {str(e)}")
        
        return html

    async def fetch_page(self, session: aiohttp.ClientSession, url: str, params: dict = None, retry_count: int = 3) -> str:
        """Fetch a page with retry logic and handle first-time visit pages"""
        for attempt in range(retry_count):
            try:
                headers = self.get_random_headers()
                
                async with session.get(url, headers=headers, params=params, timeout=30) as response:
                    html = await response.text()
                    
                    # Handle potential "Start Shopping" or first-time visit pages
                    if "Start shopping" in html or "To verify your identity" in html:
                        html = await self.handle_start_shopping(session, html)
                    
                    if response.status == 200:
                        return html
                    elif response.status == 404:
                        logging.warning(f"Page not found: {url}")
                        return ""
                    else:
                        logging.warning(f"Status {response.status} for {url}")
                        await asyncio.sleep(random.uniform(2, 5))
                        
            except Exception as e:
                logging.error(f"Error fetching {url}: {str(e)}")
                if attempt == retry_count - 1:
                    return ""
                await asyncio.sleep(random.uniform(1, 3))
        return ""

    async def parse_product(self, html: str) -> Dict[str, Any]:
        """Parse product information from HTML"""
        if not html:
            return {}
            
        soup = BeautifulSoup(html, 'html.parser')
        product = {}
        
        try:
            # Extract product details
            product['title'] = soup.select_one('span#productTitle')
            product['title'] = product['title'].text.strip() if product['title'] else "N/A"
            
            price_elem = soup.select_one('span.a-price-whole')
            product['price'] = price_elem.text.strip() if price_elem else "N/A"
            
            rating_elem = soup.select_one('span.a-icon-alt')
            product['rating'] = rating_elem.text.split()[0] if rating_elem else "N/A"
            
            reviews_elem = soup.select_one('span#acrCustomerReviewText')
            product['reviews'] = reviews_elem.text.split()[0] if reviews_elem else "N/A"
            
            # Extract specifications
            feature_bullets = soup.select('div#feature-bullets li')
            product['features'] = [bullet.text.strip() for bullet in feature_bullets]
            
            # Extract technical details
            tech_details = soup.select('div#productDetails_techSpec_section_1 tr')
            for row in tech_details:
                label = row.select_one('th')
                value = row.select_one('td')
                if label and value:
                    product[label.text.strip()] = value.text.strip()
                    
        except Exception as e:
            logging.error(f"Error parsing product: {str(e)}")
            
        return product

    async def process_search_page(self, html: str) -> List[str]:
        """Extract product URLs from search results page"""
        if not html:
            return []
            
        soup = BeautifulSoup(html, 'html.parser')
        product_links = []
        
        try:
            products = soup.select('div[data-asin]:not([data-asin=""])')
            for product in products:
                link = product.select_one('a.a-link-normal[href*="/dp/"]')
                if link and '/dp/' in link['href']:
                    product_links.append(self.base_url + link['href'])
        except Exception as e:
            logging.error(f"Error processing search page: {str(e)}")
            
        return product_links

    async def scrape_bikes(self, search_terms: List[str]):
        """Main scraping function"""
        async with aiohttp.ClientSession() as session:
            for search_term in search_terms:
                try:
                    logging.info(f"Searching for: {search_term}")
                    
                    # Search for products
                    search_params = {
                        'k': search_term,
                        'ref': 'nb_sb_noss',
                        'page': '1'  # Make sure page is a string
                    }
                    
                    html = await self.fetch_page(session, self.search_url, params=search_params)
                    product_urls = await self.process_search_page(html)
                    
                    if not product_urls:
                        logging.warning(f"No products found for '{search_term}'")
                        continue
                        
                    logging.info(f"Found {len(product_urls)} products for '{search_term}'")
                    
                    # Process products in parallel with semaphore
                    semaphore = asyncio.Semaphore(self.num_workers)
                    tasks = []
                    
                    async def bounded_fetch(url):
                        async with semaphore:
                            await self.fetch_and_parse_product(session, url)
                            await asyncio.sleep(random.uniform(1, 3))
                    
                    for url in product_urls:
                        task = asyncio.create_task(bounded_fetch(url))
                        tasks.append(task)
                    
                    if tasks:
                        # Wait for all tasks with timeout
                        await asyncio.gather(*tasks, return_exceptions=True)
                        
                    # Add delay between search terms
                    await asyncio.sleep(random.uniform(2, 4))
                        
                except Exception as e:
                    logging.error(f"Error processing search term '{search_term}': {str(e)}")

    async def fetch_and_parse_product(self, session: aiohttp.ClientSession, url: str):
        """Fetch and parse a single product"""
        try:
            html = await self.fetch_page(session, url)
            product = await self.parse_product(html)
            if product:
                product['url'] = url
                self.results.append(product)
                logging.info(f"Successfully processed: {product.get('title', 'Unknown')}")
        except Exception as e:
            logging.error(f"Error processing {url}: {str(e)}")

    def save_to_excel(self):
        """Save results to Excel file"""
        if not self.results:
            logging.warning("No results to save")
            return
            
        try:
            df = pd.DataFrame(self.results)
            
            # Clean and organize columns
            essential_cols = ['title', 'price', 'rating', 'reviews', 'url']
            other_cols = [col for col in df.columns if col not in essential_cols]
            final_cols = essential_cols + sorted(other_cols)
            
            df = df.reindex(columns=final_cols)
            
            # Save with timestamp
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            filename = f"bike_data_{timestamp}.xlsx"
            
            df.to_excel(filename, index=False, engine='openpyxl')
            logging.info(f"Data saved to {filename}")
            
        except Exception as e:
            logging.error(f"Error saving to Excel: {str(e)}")

def main():
    # List of search terms
    search_terms = [
        "mountain bike",
        "road bike",
        "electric bike",
        "hybrid bike",
        "BMX bike",
        "folding bike",
        "cruiser bike",
        "kids bike",
        "dirt bike",
        "racing bike"
    ]
    
    scraper = AmazonScraper(num_workers=10, num_agents=10)
    
    # Run the scraper
    try:
        asyncio.run(scraper.scrape_bikes(search_terms))
        scraper.save_to_excel()
    except KeyboardInterrupt:
        logging.info("Scraping interrupted by user")
        scraper.save_to_excel()  # Save any collected data
    except Exception as e:
        logging.error(f"Unexpected error: {str(e)}")
        scraper.save_to_excel()  # Save any collected data

if __name__ == "__main__":
    main()
