/* Quadretto: miglioramenti facoltativi (D28). Ogni pagina funziona anche senza questo script.
   Nessuna libreria, nessun codice inline (CSP: script-src 'self'). */
"use strict";

(function () {
  // Regolazioni del pannello: il valore accanto al cursore si aggiorna mentre lo si muove.
  document.querySelectorAll('input[type="range"]').forEach(function (slider) {
    var output = document.querySelector('output[for="' + slider.id + '"]');
    if (!output) { return; }
    slider.addEventListener("input", function () {
      output.textContent = Number(slider.value).toLocaleString("it-IT", { maximumFractionDigits: 2 });
    });
  });

  // Caricamento delle foto: una per volta, con la barra di avanzamento.
  var upload = document.querySelector("form[data-carica]");
  if (upload && window.XMLHttpRequest && window.FormData) {
    var MAX_BYTES = 25 * 1024 * 1024;
    var bar = upload.querySelector("progress");
    var report = upload.querySelector("[data-esito]");
    var submit = upload.querySelector('button[type="submit"]');
    var token = upload.querySelector('input[name="csrf_token"]').value;

    upload.addEventListener("submit", function (event) {
      var files = Array.prototype.slice.call(upload.querySelector('input[type="file"]').files);
      if (!files.length) { return; }
      event.preventDefault();
      submit.disabled = true;
      bar.hidden = false;
      bar.value = 0;
      var done = 0;
      var added = 0;
      var problems = [];

      function finish() {
        bar.value = 100;
        var text = added + (added === 1 ? " foto aggiunta." : " foto aggiunte.");
        report.textContent = [text].concat(problems).join(" ");
        if (added) {
          setTimeout(function () { window.location.reload(); }, 1500);
        } else {
          submit.disabled = false;
        }
      }

      function next() {
        if (done === files.length) { finish(); return; }
        var file = files[done];
        var position = done + 1;
        report.textContent = "Carico la foto " + position + " di " + files.length + "…";
        if (file.size > MAX_BYTES) {
          problems.push("Foto " + position + ": file troppo grande, al massimo 25 MB.");
          done += 1;
          next();
          return;
        }
        var data = new FormData();
        data.append("csrf_token", token);
        data.append("foto", file);
        var request = new XMLHttpRequest();
        request.open("POST", upload.action);
        request.setRequestHeader("Accept", "application/json");
        request.upload.onprogress = function (progress) {
          if (progress.lengthComputable) {
            bar.value = ((done + progress.loaded / progress.total) / files.length) * 100;
          }
        };
        request.onload = function () {
          var answer = {};
          try { answer = JSON.parse(request.responseText); } catch (error) { answer = {}; }
          if (request.status === 200 && answer.ok) {
            added += 1;
          } else {
            problems.push("Foto " + position + ": " + (answer.message || "non è stata accettata."));
          }
          done += 1;
          next();
        };
        request.onerror = function () {
          problems.push("Foto " + position + ": connessione interrotta.");
          done += 1;
          next();
        };
        request.send(data);
      }
      next();
    });
  }

  // "Aggiorna ora": la richiesta parte senza ricaricare la pagina; poi si aspetta che il pannello finisca.
  var refresh = document.querySelector("form[data-aggiorna]");
  if (refresh && window.fetch) {
    var note = document.querySelector("[data-messaggio]");
    var button = refresh.querySelector('button[type="submit"]');
    var initial = refresh.getAttribute("data-aggiornato");
    var LIMIT_MS = 180000;

    var wait = function (started) {
      if (Date.now() - started > LIMIT_MS) { window.location.reload(); return; }
      setTimeout(function () {
        fetch("/stato.json", { credentials: "same-origin", headers: { Accept: "application/json" } })
          .then(function (response) { return response.ok ? response.json() : Promise.reject(new Error("stato")); })
          .then(function (data) {
            if ((data.refreshed_at || "") !== initial) { window.location.reload(); } else { wait(started); }
          })
          .catch(function () { wait(started); });
      }, 4000);
    };

    if (refresh.hasAttribute("data-attesa")) { wait(Date.now()); }
    refresh.addEventListener("submit", function (event) {
      event.preventDefault();
      button.disabled = true;
      fetch(refresh.action, {
        method: "POST", body: new FormData(refresh), credentials: "same-origin", headers: { Accept: "application/json" }
      })
        .then(function (response) {
          return response.json().then(function (data) { return { ok: response.ok, data: data }; });
        })
        .then(function (result) {
          note.textContent = result.data.message;
          if (result.ok) { wait(Date.now()); } else { button.disabled = false; }
        })
        .catch(function () {
          note.textContent = "Non riesco a raggiungere il quadretto. Riprova.";
          button.disabled = false;
        });
    });
  }
}());
