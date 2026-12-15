// Shown if the app has not started after 10 seconds (kept in its own file so the page needs no inline scripts).
setTimeout(function(){
  if(window.__booted)return;
  var main=document.getElementById('main');
  document.body.classList.remove('splashing');
  main.innerHTML='<div class="gate"><h2>Couldn\'t start</h2><p>Connect to the internet, then reload.</p><button class="btn primary" id="boot-reload">Reload</button></div>';
  document.getElementById('boot-reload').addEventListener('click',function(){location.reload()});
},10000);
