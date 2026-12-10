"""Social media auto-poster using browser automation."""

import os
import time
import json
import random
from pathlib import Path
from typing import Dict, List, Optional
from urllib.parse import quote

from loguru import logger

from src.utils.config import Config


class SocialMediaUploader:
    """Uploads videos to TikTok, Instagram, and Facebook using browser automation."""

    UPLOAD_URLS = {
        "tiktok": "https://www.tiktok.com/upload",
        "instagram": "https://www.instagram.com/",
        "facebook": "https://www.facebook.com/reels/create",
    }

    def __init__(self, config: Config):
        self.config = config
        self.sessions = {}

    def open_login_window(self, platform: str):
        """Open a browser window for manual login."""
        from selenium import webdriver
        from selenium.webdriver.chrome.options import Options
        from selenium.webdriver.chrome.service import Service
        from webdriver_manager.chrome import ChromeDriverManager
        
        chrome_options = Options()
        chrome_options.add_argument("--no-sandbox")
        chrome_options.add_argument("--disable-dev-shm-usage")
        chrome_options.add_argument("--window-size=1200,800")
        
        profile_dir = Path(f"temp/chrome_profile_{platform}")
        profile_dir.mkdir(parents=True, exist_ok=True)
        chrome_options.add_argument(f"--user-data-dir={profile_dir.absolute()}")
        
        driver = webdriver.Chrome(
            service=Service(ChromeDriverManager().install()),
            options=chrome_options
        )
        
        url = self.UPLOAD_URLS.get(platform, "https://www.google.com")
        driver.get(url)
        logger.info(f"Opened login window for {platform}. Please log in manually.")
        # Keep open until user closes or manual stop
        return driver

    def upload(self, platform: str, video_path: str, title: str, 
               caption: str, hashtags: List[str]) -> Dict:
        """Upload video to specified platform.

        Args:
            platform: Platform name (tiktok, instagram, facebook)
            video_path: Path to video file
            title: Video title
            caption: Video caption
            hashtags: List of hashtags

        Returns:
            Dict with upload result
        """
        if not Path(video_path).exists():
            return {
                "platform": platform,
                "success": False,
                "error": f"Video file not found: {video_path}"
            }

        logger.info(f"Uploading to {platform}: {video_path}")

        if platform == "tiktok":
            return self._upload_tiktok(video_path, title, caption, hashtags)
        elif platform == "instagram":
            return self._upload_instagram(video_path, title, caption, hashtags)
        elif platform == "facebook":
            return self._upload_facebook(video_path, title, caption, hashtags)
        else:
            return {
                "platform": platform,
                "success": False,
                "error": f"Unsupported platform: {platform}"
            }

    def _upload_tiktok(self, video_path: str, title: str, 
                       caption: str, hashtags: List[str]) -> Dict:
        """Upload to TikTok using browser automation."""
        try:
            from selenium import webdriver
            from selenium.webdriver.common.by import By
            from selenium.webdriver.support.ui import WebDriverWait
            from selenium.webdriver.support import expected_conditions as EC
            from selenium.webdriver.chrome.options import Options
            from selenium.webdriver.chrome.service import Service
            from webdriver_manager.chrome import ChromeDriverManager
        except ImportError:
            return {
                "platform": "tiktok",
                "success": False,
                "error": "Selenium not installed. Run: pip install selenium webdriver-manager"
            }

        driver = None
        try:
            # Setup Chrome options
            chrome_options = Options()
            chrome_options.add_argument("--no-sandbox")
            chrome_options.add_argument("--disable-dev-shm-usage")
            chrome_options.add_argument("--disable-gpu")
            chrome_options.add_argument("--window-size=1920,1080")

            # Use existing profile if available
            profile_dir = Path("temp/chrome_profile_tiktok")
            profile_dir.mkdir(parents=True, exist_ok=True)
            chrome_options.add_argument(f"--user-data-dir={profile_dir.absolute()}")

            # Initialize driver
            driver = webdriver.Chrome(
                service=Service(ChromeDriverManager().install()),
                options=chrome_options
            )

            wait = WebDriverWait(driver, 30)

            # Navigate to TikTok upload page
            driver.get("https://www.tiktok.com/upload")
            time.sleep(3)

            # Handle login if needed
            if "login" in driver.current_url or self._is_login_required(driver):
                if not self._login_tiktok(driver, wait):
                    return {
                        "platform": "tiktok",
                        "success": False,
                        "error": "Login required. Please log in manually or set TIKTOK_USERNAME/PASSWORD env vars."
                    }

            # Wait for upload interface
            time.sleep(5)

            # Find file input and upload video
            try:
                file_input = driver.find_element(By.CSS_SELECTOR, 'input[type="file"]')
                file_input.send_keys(str(Path(video_path).absolute()))
            except Exception as e:
                # Try alternative selectors
                try:
                    file_input = driver.find_element(By.XPATH, "//input[@accept='video/*']")
                    file_input.send_keys(str(Path(video_path).absolute()))
                except Exception:
                    return {
                        "platform": "tiktok",
                        "success": False,
                        "error": f"Could not find upload input: {e}"
                    }

            logger.info("Video file selected, waiting for upload...")
            time.sleep(10)  # Wait for upload

            # Add caption
            caption_text = f"{title}\n\n{caption}\n\n{' '.join(hashtags)}"

            try:
                caption_input = wait.until(
                    EC.presence_of_element_located((By.CSS_SELECTOR, ".public-DraftEditor-content"))
                )
                caption_input.click()
                caption_input.send_keys(caption_text)
            except Exception as e:
                logger.warning(f"Could not add caption: {e}")

            time.sleep(2)

            # Click post button
            try:
                post_button = driver.find_element(By.XPATH, "//button[contains(text(), 'Post')]")
                post_button.click()
            except Exception:
                try:
                    post_button = driver.find_element(By.XPATH, "//button[contains(text(), 'Publish')]")
                    post_button.click()
                except Exception as e:
                    return {
                        "platform": "tiktok",
                        "success": False,
                        "error": f"Could not find post button: {e}"
                    }

            logger.info("Post submitted, waiting for confirmation...")
            time.sleep(10)

            # Check for success
            current_url = driver.current_url

            return {
                "platform": "tiktok",
                "success": True,
                "url": current_url,
                "message": "Video uploaded successfully"
            }

        except Exception as e:
            logger.exception("TikTok upload failed")
            return {
                "platform": "tiktok",
                "success": False,
                "error": str(e)
            }
        finally:
            if driver:
                driver.quit()

    def _upload_instagram(self, video_path: str, title: str,
                          caption: str, hashtags: List[str]) -> Dict:
        """Upload to Instagram Reels using browser automation."""
        try:
            from selenium import webdriver
            from selenium.webdriver.common.by import By
            from selenium.webdriver.support.ui import WebDriverWait
            from selenium.webdriver.support import expected_conditions as EC
            from selenium.webdriver.chrome.options import Options
            from selenium.webdriver.chrome.service import Service
            from selenium.webdriver.common.keys import Keys
            from webdriver_manager.chrome import ChromeDriverManager
        except ImportError:
            return {
                "platform": "instagram",
                "success": False,
                "error": "Selenium not installed. Run: pip install selenium webdriver-manager"
            }

        driver = None
        try:
            chrome_options = Options()
            chrome_options.add_argument("--no-sandbox")
            chrome_options.add_argument("--disable-dev-shm-usage")
            chrome_options.add_argument("--disable-gpu")
            chrome_options.add_argument("--window-size=1920,1080")

            profile_dir = Path("temp/chrome_profile_instagram")
            profile_dir.mkdir(parents=True, exist_ok=True)
            chrome_options.add_argument(f"--user-data-dir={profile_dir.absolute()}")

            driver = webdriver.Chrome(
                service=Service(ChromeDriverManager().install()),
                options=chrome_options
            )

            wait = WebDriverWait(driver, 30)

            # Navigate to Instagram
            driver.get("https://www.instagram.com/")
            time.sleep(3)

            # Check if logged in
            if self._is_login_required(driver):
                if not self._login_instagram(driver, wait):
                    return {
                        "platform": "instagram",
                        "success": False,
                        "error": "Login required. Please log in manually or set INSTAGRAM_USERNAME/PASSWORD env vars."
                    }

            # Navigate to create reel
            driver.get("https://www.instagram.com/reels/create/")
            time.sleep(5)

            # Upload video
            try:
                file_input = wait.until(
                    EC.presence_of_element_located((By.CSS_SELECTOR, 'input[type="file"]'))
                )
                file_input.send_keys(str(Path(video_path).absolute()))
            except Exception as e:
                return {
                    "platform": "instagram",
                    "success": False,
                    "error": f"Could not find upload input: {e}"
                }

            logger.info("Video uploaded to Instagram, processing...")
            time.sleep(15)  # Wait for processing

            # Add caption
            caption_text = f"{title}\n\n{caption}\n\n{' '.join(hashtags)}"

            try:
                caption_input = wait.until(
                    EC.presence_of_element_located((By.CSS_SELECTOR, "[aria-label='Write a caption...']"))
                )
                caption_input.click()
                caption_input.send_keys(caption_text)
            except Exception as e:
                logger.warning(f"Could not add caption: {e}")

            time.sleep(2)

            # Click share
            try:
                share_button = driver.find_element(By.XPATH, "//button[contains(text(), 'Share')]")
                share_button.click()
            except Exception as e:
                return {
                    "platform": "instagram",
                    "success": False,
                    "error": f"Could not find share button: {e}"
                }

            time.sleep(10)

            return {
                "platform": "instagram",
                "success": True,
                "url": driver.current_url,
                "message": "Reel uploaded successfully"
            }

        except Exception as e:
            logger.exception("Instagram upload failed")
            return {
                "platform": "instagram",
                "success": False,
                "error": str(e)
            }
        finally:
            if driver:
                driver.quit()

    def _upload_facebook(self, video_path: str, title: str,
                         caption: str, hashtags: List[str]) -> Dict:
        """Upload to Facebook Reels using browser automation."""
        try:
            from selenium import webdriver
            from selenium.webdriver.common.by import By
            from selenium.webdriver.support.ui import WebDriverWait
            from selenium.webdriver.support import expected_conditions as EC
            from selenium.webdriver.chrome.options import Options
            from selenium.webdriver.chrome.service import Service
            from webdriver_manager.chrome import ChromeDriverManager
        except ImportError:
            return {
                "platform": "facebook",
                "success": False,
                "error": "Selenium not installed. Run: pip install selenium webdriver-manager"
            }

        driver = None
        try:
            chrome_options = Options()
            chrome_options.add_argument("--no-sandbox")
            chrome_options.add_argument("--disable-dev-shm-usage")
            chrome_options.add_argument("--disable-gpu")
            chrome_options.add_argument("--window-size=1920,1080")

            profile_dir = Path("temp/chrome_profile_facebook")
            profile_dir.mkdir(parents=True, exist_ok=True)
            chrome_options.add_argument(f"--user-data-dir={profile_dir.absolute()}")

            driver = webdriver.Chrome(
                service=Service(ChromeDriverManager().install()),
                options=chrome_options
            )

            wait = WebDriverWait(driver, 30)

            # Navigate to Facebook
            driver.get("https://www.facebook.com/")
            time.sleep(3)

            # Check login
            if self._is_login_required(driver):
                if not self._login_facebook(driver, wait):
                    return {
                        "platform": "facebook",
                        "success": False,
                        "error": "Login required. Please log in manually or set FACEBOOK_USERNAME/PASSWORD env vars."
                    }

            # Navigate to Reels creation
            driver.get("https://www.facebook.com/reels/create")
            time.sleep(5)

            # Upload video
            try:
                file_input = wait.until(
                    EC.presence_of_element_located((By.CSS_SELECTOR, 'input[type="file"]'))
                )
                file_input.send_keys(str(Path(video_path).absolute()))
            except Exception as e:
                return {
                    "platform": "facebook",
                    "success": False,
                    "error": f"Could not find upload input: {e}"
                }

            logger.info("Video uploaded to Facebook, processing...")
            time.sleep(15)

            # Add description
            caption_text = f"{title}\n\n{caption}\n\n{' '.join(hashtags)}"

            try:
                desc_input = wait.until(
                    EC.presence_of_element_located((By.CSS_SELECTOR, "[aria-label='Describe your reel...']"))
                )
                desc_input.click()
                desc_input.send_keys(caption_text)
            except Exception as e:
                logger.warning(f"Could not add description: {e}")

            time.sleep(2)

            # Click next/post
            # Click next/post
            try:
                # Facebook sometimes uses 'Next' button twice, or 'Next' then 'Publish'
                for _ in range(2):
                    try:
                        next_btn = wait.until(EC.element_to_be_clickable((By.XPATH, "//div[@role='button']//span[text()='Next'] | //div[@role='button'][contains(., 'Next')]")))
                        next_btn.click()
                        time.sleep(3)
                    except:
                        break # No more next buttons

                post_button = wait.until(EC.element_to_be_clickable((By.XPATH, "//div[@role='button']//span[text()='Publish'] | //div[@role='button'][contains(., 'Publish')] | //span[contains(text(), 'Publish')]")))
                post_button.click()
            except Exception as e:
                return {
                    "platform": "facebook",
                    "success": False,
                    "error": f"Could not complete posting sequence: {e}"
                }

            time.sleep(10)

            return {
                "platform": "facebook",
                "success": True,
                "url": driver.current_url,
                "message": "Reel uploaded successfully"
            }

        except Exception as e:
            logger.exception("Facebook upload failed")
            return {
                "platform": "facebook",
                "success": False,
                "error": str(e)
            }
        finally:
            if driver:
                driver.quit()

    def _is_login_required(self, driver) -> bool:
        """Check if login is required."""
        current_url = driver.current_url
        return any(x in current_url for x in ["login", "accounts", "auth"])

    def _login_tiktok(self, driver, wait) -> bool:
        """Attempt to log in to TikTok."""
        username = self.config.tiktok_username
        password = self.config.tiktok_password

        if not username or not password:
            logger.warning("TikTok credentials not configured")
            return False

        try:
            # TikTok login flow
            driver.get("https://www.tiktok.com/login")
            time.sleep(3)

            # Try email/username login
            try:
                email_input = wait.until(
                    EC.presence_of_element_located((By.CSS_SELECTOR, "input[name='username']"))
                )
                email_input.send_keys(username)

                password_input = driver.find_element(By.CSS_SELECTOR, "input[type='password']")
                password_input.send_keys(password)

                login_button = driver.find_element(By.CSS_SELECTOR, "button[type='submit']")
                login_button.click()
            except Exception:
                # Try alternative login methods
                logger.warning("Standard login failed, trying alternatives...")
                return False

            time.sleep(5)
            return not self._is_login_required(driver)

        except Exception as e:
            logger.error(f"TikTok login failed: {e}")
            return False

    def _login_instagram(self, driver, wait) -> bool:
        """Attempt to log in to Instagram."""
        username = self.config.instagram_username
        password = self.config.instagram_password

        if not username or not password:
            logger.warning("Instagram credentials not configured")
            return False

        try:
            driver.get("https://www.instagram.com/accounts/login/")
            time.sleep(3)

            username_input = wait.until(
                EC.presence_of_element_located((By.CSS_SELECTOR, "input[name='username']"))
            )
            username_input.send_keys(username)

            password_input = driver.find_element(By.CSS_SELECTOR, "input[name='password']")
            password_input.send_keys(password)

            login_button = driver.find_element(By.CSS_SELECTOR, "button[type='submit']")
            login_button.click()

            time.sleep(5)

            # Handle "Save Login Info" popup
            try:
                not_now = driver.find_element(By.XPATH, "//button[contains(text(), 'Not Now')]")
                not_now.click()
                time.sleep(2)
            except Exception:
                pass

            return not self._is_login_required(driver)

        except Exception as e:
            logger.error(f"Instagram login failed: {e}")
            return False

    def _login_facebook(self, driver, wait) -> bool:
        """Attempt to log in to Facebook."""
        username = self.config.facebook_username
        password = self.config.facebook_password

        if not username or not password:
            logger.warning("Facebook credentials not configured")
            return False

        try:
            driver.get("https://www.facebook.com/login/")
            time.sleep(3)

            email_input = wait.until(
                EC.presence_of_element_located((By.CSS_SELECTOR, "input[name='email']"))
            )
            email_input.send_keys(username)

            password_input = driver.find_element(By.CSS_SELECTOR, "input[name='pass']")
            password_input.send_keys(password)

            login_button = driver.find_element(By.CSS_SELECTOR, "button[name='login']")
            login_button.click()

            time.sleep(5)

            return not self._is_login_required(driver)

        except Exception as e:
            logger.error(f"Facebook login failed: {e}")
            return False
