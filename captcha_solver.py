"""
Captcha solver for landfinder using 2Captcha API.
Handles reCAPTCHA v2/v3, hCaptcha, and Cloudflare Turnstile.
"""

import os
import time
import json
import logging
from typing import Optional, Dict, Any
import urllib.request
import urllib.parse
import urllib.error

class CaptchaSolver:
    """Solve captchas via 2Captcha API without external dependencies."""
    
    BASE_URL = "https://2captcha.com"
    
    def __init__(self, api_key: Optional[str] = None, timeout: int = 120):
        """
        Initialize captcha solver.
        
        Args:
            api_key: 2Captcha API key (defaults to TWO_CAPTCHA_API_KEY env var)
            timeout: Maximum seconds to wait for solution
        """
        self.api_key = api_key or os.environ.get('TWO_CAPTCHA_API_KEY')
        self.timeout = timeout
        self.polling_interval = 5
        
        if self.api_key:
            logging.info("Captcha solver initialized (HTTP mode)")
        else:
            logging.warning("No TWO_CAPTCHA_API_KEY environment variable set")
            logging.warning("Captcha solving disabled - set TWO_CAPTCHA_API_KEY to enable")
    
    def is_available(self) -> bool:
        """Return True if solver is ready to use."""
        return bool(self.api_key)
    
    def _make_request(self, endpoint: str, params: Dict[str, Any]) -> Optional[Dict]:
        """Make HTTP request to 2Captcha API."""
        try:
            url = f"{self.BASE_URL}/{endpoint}"
            data = urllib.parse.urlencode(params).encode('utf-8')
            
            req = urllib.request.Request(url, data=data)
            response = urllib.request.urlopen(req, timeout=30)
            
            if response.status == 200:
                result = json.loads(response.read().decode('utf-8'))
                return result
            else:
                logging.error(f"API request failed with status {response.status}")
                return None
                
        except urllib.error.URLError as e:
            logging.error(f"API URL error: {e}")
            return None
        except Exception as e:
            logging.error(f"API request error: {e}")
            return None
    
    def _poll_for_result(self, task_id: str) -> Optional[str]:
        """Poll for captcha solution result."""
        start_time = time.time()
        
        while time.time() - start_time < self.timeout:
            try:
                params = {
                    'key': self.api_key,
                    'action': 'get',
                    'id': task_id
                }
                
                result = self._make_request('res.php', params)
                if not result:
                    time.sleep(self.polling_interval)
                    continue
                
                if result.get('status') == 1:
                    return result.get('request')
                elif result.get('request') == 'CAPCHA_NOT_READY':
                    time.sleep(self.polling_interval)
                    continue
                else:
                    logging.error(f"Captcha solving failed: {result}")
                    return None
                    
            except Exception as e:
                logging.error(f"Polling error: {e}")
                time.sleep(self.polling_interval)
        
        logging.error(f"Captcha solving timed out after {self.timeout}s")
        return None
    
    def solve_recaptcha_v2(self, sitekey: str, page_url: str) -> Optional[str]:
        """Solve reCAPTCHA v2 and return token."""
        if not self.api_key:
            return None
            
        try:
            params = {
                'key': self.api_key,
                'method': 'userrecaptcha',
                'googlekey': sitekey,
                'pageurl': page_url,
                'json': 1
            }
            
            # Submit task
            result = self._make_request('in.php', params)
            if not result or result.get('status') != 1:
                logging.error(f"Failed to submit reCAPTCHA task: {result}")
                return None
            
            task_id = result.get('request')
            if not task_id:
                return None
            
            # Poll for result
            return self._poll_for_result(task_id)
            
        except Exception as e:
            logging.error(f"Failed to solve reCAPTCHA v2: {e}")
            return None
    
    def solve_recaptcha_v3(self, sitekey: str, page_url: str, action: str = 'verify') -> Optional[str]:
        """Solve reCAPTCHA v3 and return token."""
        if not self.api_key:
            return None
            
        try:
            params = {
                'key': self.api_key,
                'method': 'userrecaptcha',
                'googlekey': sitekey,
                'pageurl': page_url,
                'version': 'v3',
                'action': action,
                'min_score': 0.3,
                'json': 1
            }
            
            # Submit task
            result = self._make_request('in.php', params)
            if not result or result.get('status') != 1:
                logging.error(f"Failed to submit reCAPTCHA v3 task: {result}")
                return None
            
            task_id = result.get('request')
            if not task_id:
                return None
            
            # Poll for result
            return self._poll_for_result(task_id)
            
        except Exception as e:
            logging.error(f"Failed to solve reCAPTCHA v3: {e}")
            return None
    
    def solve_hcaptcha(self, sitekey: str, page_url: str) -> Optional[str]:
        """Solve hCaptcha and return token."""
        if not self.api_key:
            return None
            
        try:
            params = {
                'key': self.api_key,
                'method': 'hcaptcha',
                'sitekey': sitekey,
                'pageurl': page_url,
                'json': 1
            }
            
            # Submit task
            result = self._make_request('in.php', params)
            if not result or result.get('status') != 1:
                logging.error(f"Failed to submit hCaptcha task: {result}")
                return None
            
            task_id = result.get('request')
            if not task_id:
                return None
            
            # Poll for result
            return self._poll_for_result(task_id)
            
        except Exception as e:
            logging.error(f"Failed to solve hCaptcha: {e}")
            return None
    
    def solve_turnstile(self, sitekey: str, page_url: str) -> Optional[str]:
        """Solve Cloudflare Turnstile and return token."""
        if not self.api_key:
            return None
            
        try:
            params = {
                'key': self.api_key,
                'method': 'turnstile',
                'sitekey': sitekey,
                'pageurl': page_url,
                'json': 1
            }
            
            # Submit task
            result = self._make_request('in.php', params)
            if not result or result.get('status') != 1:
                logging.error(f"Failed to submit Turnstile task: {result}")
                return None
            
            task_id = result.get('request')
            if not task_id:
                return None
            
            # Poll for result
            return self._poll_for_result(task_id)
            
        except Exception as e:
            logging.error(f"Failed to solve Turnstile: {e}")
            return None
    
    def detect_and_solve(self, page, page_url: str) -> bool:
        """
        Detect captcha on page and attempt to solve it.
        Returns True if solved successfully.
        """
        try:
            # Get page content first
            content = page.content()
            
            # Check for reCAPTCHA v2
            recaptcha_elements = page.locator('[data-sitekey]').all()
            for elem in recaptcha_elements:
                sitekey = elem.get_attribute('data-sitekey')
                if sitekey:
                    # Check if it's Google reCAPTCHA
                    class_attr = elem.get_attribute('class') or ''
                    if 'g-recaptcha' in class_attr:
                        logging.info(f"Detected reCAPTCHA v2 with sitekey: {sitekey[:10]}...")
                        token = self.solve_recaptcha_v2(sitekey, page_url)
                        if token:
                            return self._inject_recaptcha_token(page, token)
            
            # Check for hCaptcha
            hcaptcha_elements = page.locator('[data-hcaptcha]').all()
            for elem in hcaptcha_elements:
                sitekey = elem.get_attribute('data-sitekey')
                if sitekey:
                    logging.info(f"Detected hCaptcha with sitekey: {sitekey[:10]}...")
                    token = self.solve_hcaptcha(sitekey, page_url)
                    if token:
                        return self._inject_hcaptcha_token(page, token)
            
            # Check for Cloudflare Turnstile
            turnstile_elements = page.locator('[data-cf-turnstile]').all()
            for elem in turnstile_elements:
                sitekey = elem.get_attribute('data-sitekey')
                if sitekey:
                    logging.info(f"Detected Cloudflare Turnstile with sitekey: {sitekey[:10]}...")
                    token = self.solve_turnstile(sitekey, page_url)
                    if token:
                        return self._inject_turnstile_token(page, token)
            
            # Check for invisible reCAPTCHA v3 in scripts
            if 'recaptcha/api.js' in content or 'google.com/recaptcha' in content:
                # Extract sitekey from page content
                import re
                # Look for sitekey in various patterns
                patterns = [
                    r'data-sitekey=["\']([^"\']+)["\']',
                    r'sitekey["\']?\s*[:=]\s*["\']([^"\']+)["\']',
                    r'"sitekey"\s*:\s*"([^"]+)"',
                    r"'sitekey'\s*:\s*'([^']+)'"
                ]
                
                for pattern in patterns:
                    matches = re.findall(pattern, content, re.I)
                    for sitekey in matches:
                        if sitekey and len(sitekey) > 10:  # Valid sitekey
                            logging.info(f"Detected invisible reCAPTCHA with sitekey: {sitekey[:10]}...")
                            token = self.solve_recaptcha_v3(sitekey, page_url)
                            if token:
                                return self._inject_recaptcha_token(page, token, v3=True)
        
        except Exception as e:
            logging.error(f"Error in detect_and_solve: {e}")
        
        return False
    
    def _inject_recaptcha_token(self, page, token: str, v3: bool = False) -> bool:
        """Inject reCAPTCHA token into page."""
        try:
            page.evaluate(f'''
                // Inject token into hidden field
                const responseField = document.getElementById('g-recaptcha-response');
                if (responseField) {{
                    responseField.value = "{token}";
                    responseField.style.display = 'block';
                }}
                
                // Also try the invisible response field
                const invisibleField = document.querySelector('[name="g-recaptcha-response"]');
                if (invisibleField) {{
                    invisibleField.value = "{token}";
                }}
                
                // Trigger callback if exists
                const callbackName = document.querySelector('.g-recaptcha')?.getAttribute('data-callback') || 'recaptchaCallback';
                if (typeof window[callbackName] === 'function') {{
                    window[callbackName]("{token}");
                }}
                
                // Dispatch change events
                if (responseField) {{
                    responseField.dispatchEvent(new Event('change', {{ bubbles: true }}));
                }}
                if (invisibleField) {{
                    invisibleField.dispatchEvent(new Event('change', {{ bubbles: true }}));
                }}
                
                console.log('reCAPTCHA token injected');
            ''')
            logging.info("reCAPTCHA token injected successfully")
            time.sleep(1)  # Let the page process the token
            return True
        except Exception as e:
            logging.error(f"Failed to inject reCAPTCHA token: {e}")
            return False
    
    def _inject_hcaptcha_token(self, page, token: str) -> bool:
        """Inject hCaptcha token into page."""
        try:
            page.evaluate(f'''
                // hCaptcha uses similar pattern
                const responseField = document.querySelector('[name="h-captcha-response"]');
                if (responseField) {{
                    responseField.value = "{token}";
                    responseField.style.display = 'block';
                    responseField.dispatchEvent(new Event('change', {{ bubbles: true }}));
                }}
                
                // Also try the textarea
                const textarea = document.querySelector('textarea[name="h-captcha-response"]');
                if (textarea) {{
                    textarea.value = "{token}";
                    textarea.dispatchEvent(new Event('change', {{ bubbles: true }}));
                }}
                
                console.log('hCaptcha token injected');
            ''')
            logging.info("hCaptcha token injected successfully")
            time.sleep(1)
            return True
        except Exception as e:
            logging.error(f"Failed to inject hCaptcha token: {e}")
            return False
    
    def _inject_turnstile_token(self, page, token: str) -> bool:
        """Inject Cloudflare Turnstile token into page."""
        try:
            page.evaluate(f'''
                // Cloudflare Turnstile
                const responseField = document.querySelector('[name="cf-turnstile-response"]');
                if (responseField) {{
                    responseField.value = "{token}";
                    responseField.style.display = 'block';
                    responseField.dispatchEvent(new Event('change', {{ bubbles: true }}));
                }}
                
                // Trigger callback if exists
                const callbackName = 'turnstileCallback';
                if (typeof window[callbackName] === 'function') {{
                    window[callbackName]("{token}");
                }}
                
                console.log('Turnstile token injected');
            ''')
            logging.info("Cloudflare Turnstile token injected successfully")
            time.sleep(1)
            return True
        except Exception as e:
            logging.error(f"Failed to inject Turnstile token: {e}")
            return False

# Global instance for convenience
_solver_instance = None

def get_solver() -> CaptchaSolver:
    """Get or create global captcha solver instance."""
    global _solver_instance
    if _solver_instance is None:
        _solver_instance = CaptchaSolver()
    return _solver_instance
