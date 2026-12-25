import os,secrets,subprocess,sys,time,tempfile
from pathlib import Path
import httpx,jwt
from playwright.sync_api import sync_playwright,expect

root=Path(__file__).resolve().parents[1]
(root/'screenshots').mkdir(exist_ok=True)
tmp=tempfile.TemporaryDirectory()
pw=secrets.token_urlsafe(26)
key=secrets.token_urlsafe(45)
env=dict(os.environ, DATABASE_BACKEND="sqlite",DATABASE_PATH=tmp.name+'/demo.sqlite',ENGINEER_USERNAME='engineer',ENGINEER_PASSWORD=pw,JWT_SECRET=key,GEMINI_API_KEY='')
url='http://127.0.0.1:18651'
server=subprocess.Popen([sys.executable,'-m','uvicorn','app.main:app','--port','18651'],cwd=root,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
try:
 with httpx.Client(trust_env=False) as api:
  for _ in range(100):
   try:
    if server.poll() is not None: raise RuntimeError('Test server exited. Check port 18651.')
    if api.get(url+'/api/health').is_success:break
   except httpx.ConnectError:pass
   time.sleep(.2)
 with sync_playwright() as p:
  b=p.chromium.launch(executable_path=os.environ.get('BROWSER_EXECUTABLE'),args=['--no-sandbox','--no-proxy-server'])
  page=b.new_page(viewport={'width':1440,'height':980},device_scale_factor=1)
  page.set_default_timeout(6500)
  errors=[];requests=[];failures=[]
  page.on('pageerror',lambda e:errors.append(str(e)))
  page.on('console',lambda msg:errors.append(msg.text) if msg.type=='error' else None)
  page.on('request',lambda req:requests.append((req.method,req.url)))
  def btn(name):return page.get_by_role('button',name=name,exact=True)
  def nav(name):btn(name).click()
  def idle():page.wait_for_function("!document.querySelector('#workspace').inert")
  def login(secret):
   page.locator('#username').fill('engineer');page.locator('#password').fill(secret);btn('Sign in').click()
  page.goto(url);login('deliberately-wrong');expect(page.locator('#loginmsg')).to_contain_text('Invalid')
  login(pw);expect(page.get_by_text('No machines registered')).to_be_visible()
  btn('+ Register').click();page.locator('#code').fill('M001');page.locator('#mname').fill('Training station');btn('Register machine').click()
  expect(page.locator('#context')).to_contain_text('Training station')
  expect(page.get_by_text('No saved assessment for this reading.')).to_be_visible()
  subprocess.run([sys.executable,'-m','scripts.replay','--port','18651'],cwd=root,env=env,check=True,stdout=subprocess.DEVNULL)
  btn('Refresh backend data').click();page.locator('#machine').select_option(label='NASA-FD001-HIST-100')
  expect(page.locator('.cycle')).to_contain_text('200')
  print('Overview data loaded',flush=True)
  page.screenshot(path=str(root/'screenshots/overview.png'),full_page=True)
  page.locator('[data-triage]').first.click()
  expect(page.get_by_text('Assessment context',exact=True)).to_be_visible()
  expect(page.locator('#content')).to_contain_text('Cycle 200')
  nav('Monitoring');expect(page.locator('.sensor')).to_have_count(6)
  page.locator('#sensor').select_option('sensor_11')
  assert page.evaluate("Chart.getChart('sensorchart').data.datasets[0].data.length")==200
  btn('Reset playback').click();expect(page.locator('#slider')).to_have_value('0')
  btn('Next cycle').click();btn('Previous cycle').click();page.locator('#speed').select_option('1')
  n=len(requests);btn('Play').click()
  page.wait_for_function("Number(document.getElementById('slider').value) > 0")
  btn('Pause').click()
  assert int(page.locator('#slider').input_value())>0
  assert not any(method=='POST' for method,path in requests[n:])
  page.locator('#slider').fill('199');page.locator('#slider').dispatch_event('change')
  nav('Analytics');assert page.evaluate("Chart.getChart('riskchart').data.datasets.length")==4
  expect(page.get_by_text('Ranked sensor deviations')).to_be_visible()
  expect(page.get_by_label('Heuristic health score')).to_be_visible()
  expect(page.get_by_text('Recent change · cycles 191–200')).to_be_visible()
  page.screenshot(path=str(root/'screenshots/analytics.png'),full_page=True)
  nav('AI assistant');btn('Retrieve evidence').click();btn('Generate recommendation').click()
  expect(page.get_by_text('Evidence-only fallback',exact=True)).to_be_visible()
  expect(page.get_by_text('Fallback reason · missing_key')).to_be_visible()
  btn('Open engineer review').click()
  page.locator('#reviewcomment').fill('Reviewed the historical pressure and temperature deviations.')
  btn('Approve').click();page.locator('#actiontext').fill('Compared cycle 200 measurements with their early-life baselines.')
  # Lose first response after server commits, retry through unchanged form.
  action_urls=[]
  def lose(route):
   action_urls.append(route.request.url);route.fetch();route.fulfill(status=503,content_type='application/json',body='{"detail":"Simulated response loss. Retry."}')
  page.route('**/actions/*',lose)
  btn('Record action').click();expect(page.locator('#message')).to_contain_text('Retry')
  page.unroute('**/actions/*');btn('Record action').click()
  expect(page.get_by_text('Compared cycle 200 measurements with their early-life baselines.',exact=True)).to_be_visible()
  urls=[u for method,u in requests if '/actions/' in u and method=='PUT']
  assert len(set(urls))==1 and len(urls)==2
  nav('History');expect(page.get_by_role('cell',name='inspection',exact=True)).to_have_count(1)
  btn('Recommendation #1').click();expect(page.get_by_text('Saved recommendation #1')).to_be_visible()
  page.locator('summary').click();expect(page.get_by_text('Sources and generation details')).to_be_visible()
  page.screenshot(path=str(root/'screenshots/assistant.png'),full_page=True)
  nav('Overview');page.screenshot(path=str(root/'screenshots/overview.png'),full_page=True);btn('Light theme').click();page.reload();expect(page.locator('html')).to_have_class('light');idle()
  page.set_viewport_size({'width':390,'height':844});page.reload();idle()
  page.wait_for_selector('#sensorchart')
  assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
  page.screenshot(path=str(root/'screenshots/mobile-light.png'),full_page=True)
  btn('Toggle navigation').click();nav('History');expect(page.locator('#title')).to_have_text('Maintenance history')
  btn('Toggle navigation').click();nav('AI assistant');expect(page.get_by_text('Saved recommendation #1')).to_be_visible()
  page.route('**/api/machines',lambda route:route.fulfill(status=503,content_type='application/json',body='{"detail":"Database temporarily unavailable"}'))
  btn('Refresh backend data').click();expect(page.locator('#message')).to_contain_text('Database temporarily unavailable');page.unroute('**/api/machines')
  expired=jwt.encode({'sub':'1','exp':1,'iat':0,'iss':'fd001-maintenance'},key,algorithm='HS256')
  page.evaluate('(v)=>sessionStorage.setItem("fd_token",v)',expired);page.reload();expect(page.locator('#loginmsg')).to_contain_text('Session expired')
  login(pw);idle();btn('Toggle navigation').click();btn('Sign out').click();expect(page.locator('#credentials')).to_be_visible()
  assert page.evaluate("sessionStorage.getItem('fd_token')")==None
  assert all(u.startswith(url) for _,u in requests)
  unexpected=[e for e in errors if not ('Failed to load resource' in e and ('401' in e or '503' in e))]
  assert not unexpected,unexpected
  print('BROWSER OK. Expected negative-case console messages:',errors,flush=True)
  b.close()
finally:
 server.terminate();server.wait();tmp.cleanup()
