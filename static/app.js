let currentUser = null;
let ws = null;
let victimMap = null;
let responderMap = null;
let victimMarker = null;
let responderMarker = null;
let currentCoords = null;
let mapboxToken = "";

const loginView = document.getElementById("loginView");
const victimView = document.getElementById("victimView");
const responderView = document.getElementById("responderView");

document.getElementById("themeToggle").onclick = () => {
  const html = document.documentElement;
  html.setAttribute("data-theme", html.getAttribute("data-theme") === "light" ? "dark" : "light");
};

async function initConfig() {
  const res = await fetch("/api/config");
  const data = await res.json();
  mapboxToken = data.mapboxToken;
}

async function api(path, options = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options
  });
  return res.json();
}

async function login() {
  const name = document.getElementById("nameInput").value.trim();
  const role = document.getElementById("roleSelect").value;
  if (!name) return alert("Enter name");

  currentUser = await api("/api/login", {
    method: "POST",
    body: JSON.stringify({ name, role })
  });

  loginView.classList.add("hidden");

  connectWebSocket();

  if (role === "victim") {
    victimView.classList.remove("hidden");
    initVictimMap();
    loadVictimData();
  } else {
    responderView.classList.remove("hidden");
    initResponderMap();
    loadResponderData();
  }
}

function connectWebSocket() {
  const protocol = location.protocol === "https:" ? "wss" : "ws";
  ws = new WebSocket(`${protocol}://${location.host}/ws/${currentUser.role}/${currentUser.id}`);

  ws.onmessage = async (event) => {
    const msg = JSON.parse(event.data);

    if (currentUser.role === "victim" && msg.event === "status_update") {
      document.getElementById("victimStatus").innerHTML = `Status: <span class="badge">${msg.data.status}</span>`;
      loadVictimData();
    }

    if (currentUser.role === "responder") {
      if (["new_emergency", "alert", "low_units", "queue_update", "location_update"].includes(msg.event)) {
        prependAlert(JSON.stringify(msg.data));
        loadResponderData();
        if (msg.event === "new_emergency" && msg.data.latitude && msg.data.longitude) {
          setResponderMarker(msg.data.longitude, msg.data.latitude);
        }
        if (msg.event === "location_update" && msg.data.longitude && msg.data.latitude) {
          setResponderMarker(msg.data.longitude, msg.data.latitude);
        }
      }
    }
  };
}

function prependAlert(text) {
  const div = document.createElement("div");
  div.className = "item";
  div.textContent = text;
  document.getElementById("liveAlerts").prepend(div);
}

function initVictimMap() {
  if (!mapboxToken) return;
  mapboxgl.accessToken = mapboxToken;
  victimMap = new mapboxgl.Map({
    container: "victimMap",
    style: "mapbox://styles/mapbox/standard",
    center: [77.5946, 12.9716],
    zoom: 11
  });

  victimMap.addControl(new mapboxgl.GeolocateControl({
    positionOptions: { enableHighAccuracy: true },
    trackUserLocation: true,
    showUserHeading: true
  }));
}

function initResponderMap() {
  if (!mapboxToken) return;
  mapboxgl.accessToken = mapboxToken;
  responderMap = new mapboxgl.Map({
    container: "responderMap",
    style: "mapbox://styles/mapbox/standard",
    center: [77.5946, 12.9716],
    zoom: 10
  });
}

function setVictimMarker(lng, lat) {
  if (!victimMap) return;
  if (victimMarker) victimMarker.remove();
  victimMarker = new mapboxgl.Marker({ color: "red" }).setLngLat([lng, lat]).addTo(victimMap);
  victimMap.flyTo({ center: [lng, lat], zoom: 14 });
}

function setResponderMarker(lng, lat) {
  if (!responderMap) return;
  if (responderMarker) responderMarker.remove();
  responderMarker = new mapboxgl.Marker({ color: "orange" }).setLngLat([lng, lat]).addTo(responderMap);
  responderMap.flyTo({ center: [lng, lat], zoom: 13 });
}

document.getElementById("getLocationBtn").onclick = () => {
  navigator.geolocation.getCurrentPosition((pos) => {
    currentCoords = {
      latitude: pos.coords.latitude,
      longitude: pos.coords.longitude
    };
    document.getElementById("locationText").textContent =
      `${currentCoords.latitude.toFixed(5)}, ${currentCoords.longitude.toFixed(5)}`;
    setVictimMarker(currentCoords.longitude, currentCoords.latitude);

    if (document.getElementById("shareLiveLocation").checked && ws) {
      ws.send(JSON.stringify({
        event: "location_update",
        data: {
          user_id: currentUser.id,
          ...currentCoords
        }
      }));
    }
  });
};

document.getElementById("reportBtn").onclick = async () => {
  const type = document.getElementById("emergencyType").value;
  const note = document.getElementById("emergencyNote").value;
  const share_live_location = document.getElementById("shareLiveLocation").checked;

  const payload = {
    victim_id: currentUser.id,
    type,
    note,
    latitude: currentCoords?.latitude || null,
    longitude: currentCoords?.longitude || null,
    share_live_location
  };

  const emergency = await api("/api/emergencies", {
    method: "POST",
    body: JSON.stringify(payload)
  });

  document.getElementById("victimStatus").innerHTML =
    `Emergency #${emergency.id} <span class="badge">${emergency.status}</span>`;

  loadVictimData();
};

async function loadVictimData() {
  const rows = await api(`/api/emergencies?role=victim&user_id=${currentUser.id}`);
  const history = document.getElementById("victimHistory");
  history.innerHTML = "";
  rows.forEach(row => {
    const div = document.createElement("div");
    div.className = "item";
    div.innerHTML = `<strong>#${row.id}</strong> ${row.type} <span class="badge">${row.status}</span><br>${row.note || ""}`;
    history.appendChild(div);
  });
  if (rows[0]) {
    document.getElementById("victimStatus").innerHTML =
      `Emergency #${rows[0].id} <span class="badge">${rows[0].status}</span>`;
  }
}

async function loadResponderData() {
  const emergencies = await api(`/api/emergencies?role=responder&user_id=${currentUser.id}`);
  const units = await api(`/api/support-units`);
  const alerts = await api(`/api/alerts?role=responder`);

  const queue = document.getElementById("emergencyQueue");
  queue.innerHTML = "";
  emergencies.forEach(e => {
    const div = document.createElement("div");
    div.className = "item";
    div.innerHTML = `
      <strong>#${e.id}</strong> ${e.type} <span class="badge">${e.status}</span><br>
      ${e.note || ""}
      <div class="row-actions">
        <button onclick="updateStatus(${e.id}, 'accepted')">Accept</button>
        <button onclick="updateStatus(${e.id}, 'assigned')">Assign</button>
        <button onclick="updateStatus(${e.id}, 'resolved')">Resolve</button>
      </div>
    `;
    div.onclick = () => {
      if (e.longitude && e.latitude) setResponderMarker(e.longitude, e.latitude);
    };
    queue.appendChild(div);
  });

  const unitList = document.getElementById("unitList");
  unitList.innerHTML = "";
  const availableCount = units.filter(u => u.is_available).length;
  document.getElementById("unitWarning").classList.toggle("hidden", availableCount >= 3);

  units.forEach(u => {
    const div = document.createElement("div");
    div.className = "item";
    div.innerHTML = `${u.name} - ${u.unit_type} <span class="badge">${u.is_available ? "available" : "busy"}</span>`;
    unitList.appendChild(div);
  });

  const liveAlerts = document.getElementById("liveAlerts");
  liveAlerts.innerHTML = "";
  alerts.forEach(a => {
    const div = document.createElement("div");
    div.className = "item";
    div.textContent = a.message;
    liveAlerts.appendChild(div);
  });
}

async function updateStatus(id, status) {
  await api(`/api/emergencies/${id}/status`, {
    method: "PATCH",
    body: JSON.stringify({
      responder_id: currentUser.id,
      status,
      note: ""
    })
  });
  loadResponderData();
}

document.getElementById("addUnitBtn").onclick = async () => {
  const name = document.getElementById("unitName").value.trim();
  const unit_type = document.getElementById("unitType").value.trim();
  if (!name || !unit_type) return;
  await api("/api/support-units", {
    method: "POST",
    body: JSON.stringify({ name, unit_type })
  });
  document.getElementById("unitName").value = "";
  document.getElementById("unitType").value = "";
  loadResponderData();
};

document.getElementById("loginBtn").onclick = async () => {
  await initConfig();
  login();
};