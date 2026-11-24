import {
  clearSession,
  createTransaction,
  deleteTransaction,
  getMonthlyAnalytics,
  getToken,
  getWalletSummary,
  listTransactions,
  login,
  simulatePurchase,
} from "./api.js";

const USER_KEY = "finanru_user";
const LOCAL_STATE_KEY = "finanru_local_state_v1";

const formatCOP = (num) =>
  new Intl.NumberFormat("es-CO", {
    style: "currency",
    currency: "COP",
    maximumFractionDigits: 0,
  }).format(Number(num) || 0);

let state = {
  slogan: "",
  profile: {
    role: "Usuario FinanRu",
    monthlyIncome: 3100000,
    goalName: "Meta de Ahorro 2026",
    goalTarget: 5000000,
    goalSaved: 0,
    aspirations: "Cumplir mis metas de ahorro y mantener mis finanzas ordenadas.",
  },
  accounts: [
    { id: "acc-cash", group: "efectivo", name: "Efectivo Billetera", balance: 0, icon: "💵" },
    { id: "acc-nequi", group: "digital", name: "Nequi", balance: 0, icon: "📱" },
    { id: "acc-card", group: "tarjeta", name: "Tarjeta / Banco", balance: 0, icon: "💳" },
  ],
  goals: [],
  debts: [],
  transactions: [],
};

function loadLocalExtras() {
  try {
    const raw = localStorage.getItem(LOCAL_STATE_KEY);
    if (!raw) return;
    const parsed = JSON.parse(raw);
    if (parsed.slogan !== undefined) state.slogan = parsed.slogan;
    if (parsed.profile) state.profile = { ...state.profile, ...parsed.profile };
    if (Array.isArray(parsed.goals)) state.goals = parsed.goals;
    if (Array.isArray(parsed.debts)) state.debts = parsed.debts;
  } catch (_) {}
}

function saveLocalExtras() {
  try {
    localStorage.setItem(
      LOCAL_STATE_KEY,
      JSON.stringify({
        slogan: state.slogan,
        profile: state.profile,
        goals: state.goals,
        debts: state.debts,
      })
    );
  } catch (_) {}
}

function saveUser(user) {
  if (!user) localStorage.removeItem(USER_KEY);
  else localStorage.setItem(USER_KEY, JSON.stringify(user));
}

function getSavedUser() {
  try {
    return JSON.parse(localStorage.getItem(USER_KEY) || "null");
  } catch (_) {
    return null;
  }
}

function setLoggedInUI(loggedIn, user = null) {
  document.getElementById("auth-screen").classList.toggle("hidden", loggedIn);
  document.getElementById("app-shell").classList.toggle("hidden", !loggedIn);
  if (loggedIn) {
    const u = user || getSavedUser();
    document.getElementById("user-badge").textContent = u?.nombre || u?.email || "Activo";
    document.getElementById("slogan-display").textContent =
      state.slogan || "Tu eslogan aquí — haz clic para editarlo";
  }
}

function mapBackendToState(summary, txData) {
  const cuentas = Array.isArray(summary?.cuentas) ? summary.cuentas : [];
  if (cuentas.length) {
    state.accounts = cuentas.map((c, idx) => {
      const tipo = String(c.tipo_cuenta || "").toLowerCase();
      let group = "tarjeta";
      let icon = "💳";
      if (tipo.includes("efect")) {
        group = "efectivo";
        icon = "💵";
      } else if (tipo.includes("nequi") || tipo.includes("digi") || tipo.includes("bille")) {
        group = "digital";
        icon = "📱";
      } else if (idx === 0 && !tipo) {
        group = "efectivo";
        icon = "💵";
      }
      return {
        id: String(c.id ?? `acc-${idx}`),
        group,
        name: c.nombre || `Cuenta ${idx + 1}`,
        balance: Number(c.saldo_actual) || 0,
        icon,
      };
    });
  }

  const rawTxs = Array.isArray(txData?.transacciones)
    ? txData.transacciones
    : Array.isArray(txData)
      ? txData
      : [];

  state.transactions = rawTxs.map((t, i) => {
    const isIngreso = String(t.tipo_movimiento || "").toUpperCase() === "INGRESO";
    const clasif = isIngreso
      ? "INGRESO"
      : String(t.clasificacion || "CASUAL").toUpperCase() === "FIJO"
        ? "FIJO"
        : "CASUAL";
    return {
      id: t.id ?? i + 1,
      date: String(t.fecha || "2026-11-24").slice(0, 10),
      desc: t.descripcion || t.categoria || "Movimiento",
      origin: isIngreso ? t.categoria || "Ingreso" : "",
      type: isIngreso ? "INGRESO" : "GASTO",
      classification: clasif,
      category: t.categoria || "General",
      accountId: String(t.cuenta_id ?? state.accounts[0]?.id ?? ""),
      amount: Number(t.monto) || 0,
    };
  });
}

async function syncFromBackend() {
  const [summary, txData] = await Promise.all([
    getWalletSummary(),
    listTransactions(),
    getMonthlyAnalytics().catch(() => null),
  ]);
  mapBackendToState(summary, txData);
  renderAllFinancials();
  updateMascotState();
  renderTable();
  generateDynamicAdvice();
}

function renderAllFinancials() {
  const listEf = document.getElementById("list-efectivo");
  const listDig = document.getElementById("list-digital");
  const listTar = document.getElementById("list-tarjeta");
  const txAccSelect = document.getElementById("tx-account");
  const payDebtSelect = document.getElementById("pay-debt-account");
  const goalAccSelect = document.getElementById("goal-account");
  const depositGoalSelect = document.getElementById("deposit-goal-account");

  [listEf, listDig, listTar, txAccSelect, payDebtSelect, goalAccSelect, depositGoalSelect].forEach(
    (el) => {
      if (el) el.innerHTML = "";
    }
  );

  let sumEf = 0,
    sumDig = 0,
    sumTar = 0;

  state.accounts.forEach((acc) => {
    if (acc.group === "efectivo") sumEf += acc.balance;
    else if (acc.group === "digital") sumDig += acc.balance;
    else sumTar += acc.balance;

    const label = `${acc.icon} ${acc.name} (${formatCOP(acc.balance)})`;
    [txAccSelect, payDebtSelect, goalAccSelect, depositGoalSelect].forEach((sel) => {
      if (!sel) return;
      const opt = document.createElement("option");
      opt.value = acc.id;
      opt.textContent = label;
      sel.appendChild(opt);
    });

    const card = document.createElement("div");
    card.className =
      "bg-slate-900 border border-slate-800 rounded-xl p-3 flex items-center justify-between gap-2";
    card.innerHTML = `
      <div>
        <div class="text-xs font-bold text-white">${acc.icon} ${acc.name}</div>
        <div class="text-sm font-extrabold text-emerald-400 mt-0.5">${formatCOP(acc.balance)}</div>
      </div>
    `;

    if (acc.group === "efectivo") listEf.appendChild(card);
    else if (acc.group === "digital") listDig.appendChild(card);
    else listTar.appendChild(card);
  });

  const totalAvailable = sumEf + sumDig + sumTar;
  document.getElementById("subtotal-efectivo").textContent = formatCOP(sumEf);
  document.getElementById("subtotal-digital").textContent = formatCOP(sumDig);
  document.getElementById("subtotal-tarjeta").textContent = formatCOP(sumTar);
  document.getElementById("wallet-page-total").textContent = formatCOP(totalAvailable);
  document.getElementById("home-total-available").textContent = formatCOP(totalAvailable);
  document.getElementById("home-available-breakdown").textContent =
    `Efectivo ${formatCOP(sumEf)} • Digital ${formatCOP(sumDig)} • Tarjetas ${formatCOP(sumTar)}`;

  const goalsGrid = document.getElementById("goals-grid");
  goalsGrid.innerHTML = "";
  let totalGoalsSaved = 0;

  if (!state.goals.length) {
    goalsGrid.innerHTML = `<div class="col-span-full text-center py-8 text-xs text-emerald-300/70 border border-dashed border-emerald-500/30 rounded-xl">Aún no has creado metas económicas. Pulsa "+ Nueva Meta Económica".</div>`;
  }

  state.goals.forEach((g) => {
    totalGoalsSaved += g.savedAmount;
    const missing = Math.max(0, g.targetAmount - g.savedAmount);
    const pct =
      g.targetAmount > 0 ? Math.min(100, Math.round((g.savedAmount / g.targetAmount) * 100)) : 100;

    const gCard = document.createElement("div");
    gCard.className =
      "bg-slate-950/85 border border-emerald-500/35 rounded-2xl p-4 flex flex-col justify-between space-y-3";
    gCard.innerHTML = `
      <div>
        <div class="flex items-start justify-between gap-2">
          <div>
            <span class="inline-block px-2.5 py-0.5 rounded-md text-[10px] font-bold bg-emerald-500/15 text-emerald-300 border border-emerald-500/30 mb-1">${g.category}</span>
            <h4 class="text-base font-extrabold text-white">${g.name}</h4>
          </div>
          <button onclick="deleteGoal('${g.id}')" class="px-2 py-1 rounded-lg bg-slate-900 hover:bg-rose-500/20 text-slate-400 hover:text-rose-400 text-xs font-semibold">Eliminar</button>
        </div>
        <p class="text-xs text-slate-300 mt-1">⏳ Plazo: <strong class="text-emerald-300">${g.term}</strong></p>
      </div>
      <div class="space-y-1.5">
        <div class="flex justify-between text-xs">
          <span class="text-slate-300">Ahorrado: <strong class="text-emerald-400">${formatCOP(g.savedAmount)}</strong> / ${formatCOP(g.targetAmount)}</span>
          <span class="font-bold text-teal-300">Falta: ${formatCOP(missing)}</span>
        </div>
        <div class="w-full h-3 bg-slate-800 rounded-full overflow-hidden p-0.5">
          <div class="h-full bg-gradient-to-r from-emerald-500 to-teal-400 rounded-full" style="width: ${pct}%"></div>
        </div>
      </div>
      <div class="flex items-center justify-between pt-2 border-t border-emerald-500/15">
        <span class="text-[11px] font-bold text-emerald-400">${pct}% alcanzado</span>
        <button onclick="openDepositGoalModal('${g.id}')" class="px-3 py-1.5 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-extrabold">+ Abonar a Meta</button>
      </div>
    `;
    goalsGrid.appendChild(gCard);
  });

  document.getElementById("goals-page-total-saved").textContent = formatCOP(totalGoalsSaved);
  document.getElementById("home-total-goals-saved").textContent = formatCOP(totalGoalsSaved);
  document.getElementById("home-goals-count").textContent = `${state.goals.length} meta(s) activa(s)`;

  const debtsGrid = document.getElementById("debts-grid");
  debtsGrid.innerHTML = "";
  let totalRemainingDebt = 0;

  if (!state.debts.length) {
    debtsGrid.innerHTML = `<div class="col-span-full text-center py-8 text-xs text-slate-500 border border-dashed border-slate-800 rounded-xl">No tienes deudas registradas. Pulsa "+ Agregar Deuda".</div>`;
  }

  state.debts.forEach((d) => {
    const remaining = Math.max(0, d.totalAmount - d.paidAmount);
    totalRemainingDebt += remaining;
    const pct =
      d.totalAmount > 0 ? Math.min(100, Math.round((d.paidAmount / d.totalAmount) * 100)) : 100;

    const dCard = document.createElement("div");
    dCard.className = "bg-slate-950/80 border border-slate-800 rounded-2xl p-4 flex flex-col justify-between space-y-3";
    dCard.innerHTML = `
      <div>
        <div class="flex items-start justify-between gap-2">
          <div>
            <span class="inline-block px-2 py-0.5 rounded-md text-[10px] font-bold bg-rose-500/15 text-rose-300 border border-rose-500/25 mb-1">${d.type}</span>
            <h4 class="text-base font-extrabold text-white">${d.creditor}</h4>
          </div>
          <button onclick="deleteDebt('${d.id}')" class="px-2 py-1 rounded-lg bg-slate-900 hover:bg-rose-500/20 text-slate-400 hover:text-rose-400 text-xs font-semibold">Eliminar</button>
        </div>
        <p class="text-xs text-slate-400 mt-1">⏳ Plazo: <strong class="text-slate-200">${d.term}</strong></p>
      </div>
      <div class="space-y-1.5">
        <div class="flex justify-between text-xs">
          <span class="text-slate-400">Pagado: <strong class="text-emerald-400">${formatCOP(d.paidAmount)}</strong> / ${formatCOP(d.totalAmount)}</span>
          <span class="font-bold text-rose-400">Falta: ${formatCOP(remaining)}</span>
        </div>
        <div class="w-full h-2.5 bg-slate-800 rounded-full overflow-hidden">
          <div class="h-full bg-gradient-to-r from-rose-500 to-emerald-400 rounded-full" style="width: ${pct}%"></div>
        </div>
      </div>
      <div class="flex items-center justify-between pt-2 border-t border-slate-800/80">
        <span class="text-[11px] font-semibold text-slate-400">${pct}% liquidado</span>
        <button onclick="openPayDebtModal('${d.id}')" class="px-3 py-1.5 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/30 text-emerald-300 text-xs font-bold">💸 Registrar Abono</button>
      </div>
    `;
    debtsGrid.appendChild(dCard);
  });

  document.getElementById("debts-page-total").textContent = formatCOP(totalRemainingDebt);
  document.getElementById("home-total-debt").textContent = formatCOP(totalRemainingDebt);
  document.getElementById("home-debt-count").textContent = `${state.debts.length} deuda(s) activa(s)`;

  const netWorth = totalAvailable + totalGoalsSaved - totalRemainingDebt;
  const netEl = document.getElementById("home-net-worth");
  netEl.textContent = formatCOP(netWorth);
  netEl.className = `text-2xl font-extrabold mt-1.5 ${netWorth >= 0 ? "text-white" : "text-rose-400"}`;

  updateProfileUI();
}

function updateMascotState() {
  const ym = document.getElementById("home-month-select").value;
  const monthTxs = state.transactions.filter((t) => t.date.startsWith(ym));
  const inc = monthTxs.filter((t) => t.type === "INGRESO").reduce((s, t) => s + t.amount, 0);
  const exp = monthTxs.filter((t) => t.type === "GASTO").reduce((s, t) => s + t.amount, 0);
  const bal = inc - exp;
  const ratio = inc > 0 ? exp / inc : exp > 0 ? 1.2 : 0;

  document.getElementById("mascot-inc").textContent = formatCOP(inc);
  document.getElementById("mascot-exp").textContent = formatCOP(exp);
  document.getElementById("mascot-bal").textContent = formatCOP(bal);

  const svgBox = document.getElementById("mascot-svg-container");
  const badge = document.getElementById("mascot-badge");
  const title = document.getElementById("mascot-title");
  const msg = document.getElementById("mascot-message");

  if (bal < 0 || ratio > 0.95) {
    svgBox.className = "relative z-10 mascot-sad";
    badge.className =
      "inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-bold bg-rose-500/15 text-rose-400 border border-rose-500/30";
    badge.textContent = "● Economía en Rojo";
    title.textContent = "¡Cuidado! Mes ajustado o en negativo";
    msg.textContent = `Balance del mes: ${formatCOP(bal)}. Revisa gastos casuales.`;
    svgBox.innerHTML = `<svg width="124" height="124" viewBox="0 0 140 140" fill="none"><circle cx="70" cy="72" r="46" fill="#1e1b2e" stroke="#f43f5e" stroke-width="4"/><circle cx="54" cy="68" r="5" fill="#fda4af"/><circle cx="86" cy="68" r="5" fill="#fda4af"/><path d="M52 94 Q70 78 88 94" stroke="#f43f5e" stroke-width="4" stroke-linecap="round" fill="none"/></svg>`;
  } else if (ratio > 0.72) {
    svgBox.className = "relative z-10 mascot-warn";
    badge.className =
      "inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-bold bg-amber-500/15 text-amber-400 border border-amber-500/30";
    badge.textContent = "● Economía en Precaución";
    title.textContent = "Vas ajustado este mes";
    msg.textContent = `Has usado el ${Math.round(ratio * 100)}% de tus ingresos del mes.`;
    svgBox.innerHTML = `<svg width="124" height="124" viewBox="0 0 140 140" fill="none"><circle cx="70" cy="72" r="46" fill="#1c1917" stroke="#f59e0b" stroke-width="4"/><circle cx="54" cy="65" r="5.5" fill="#fde68a"/><circle cx="86" cy="65" r="5.5" fill="#fde68a"/><line x1="52" y1="88" x2="88" y2="85" stroke="#f59e0b" stroke-width="4" stroke-linecap="round"/></svg>`;
  } else {
    svgBox.className = "relative z-10 mascot-happy";
    badge.className =
      "inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-bold bg-emerald-500/15 text-emerald-400 border border-emerald-500/30";
    badge.textContent = "● Economía en Verde";
    title.textContent = "¡Vas súper bien este mes!";
    msg.textContent = `Disponible del mes: ${formatCOP(bal)}.`;
    svgBox.innerHTML = `<svg width="124" height="124" viewBox="0 0 140 140" fill="none"><circle cx="70" cy="72" r="46" fill="#06281e" stroke="#10b981" stroke-width="4"/><path d="M47 64 Q54 56 61 64" stroke="#6ee7b7" stroke-width="4" stroke-linecap="round" fill="none"/><path d="M79 64 Q86 56 93 64" stroke="#6ee7b7" stroke-width="4" stroke-linecap="round" fill="none"/><path d="M50 82 Q70 100 90 82" stroke="#10b981" stroke-width="4.5" stroke-linecap="round" fill="none"/></svg>`;
  }
}

function renderTable() {
  const year = document.getElementById("filter-year").value;
  const month = document.getElementById("filter-month").value;
  const classFilter = document.getElementById("filter-class").value;
  const ym = `${year}-${month}`;

  const monthTxs = state.transactions.filter((t) => t.date.startsWith(ym));
  const sumIng = monthTxs.filter((t) => t.type === "INGRESO").reduce((s, t) => s + t.amount, 0);
  const sumFijo = monthTxs
    .filter((t) => t.classification === "FIJO")
    .reduce((s, t) => s + t.amount, 0);
  const sumCasual = monthTxs
    .filter((t) => t.classification === "CASUAL")
    .reduce((s, t) => s + t.amount, 0);

  document.getElementById("tbl-sum-ing").textContent = formatCOP(sumIng);
  document.getElementById("tbl-sum-fijo").textContent = formatCOP(sumFijo);
  document.getElementById("tbl-sum-casual").textContent = formatCOP(sumCasual);
  document.getElementById("tbl-sum-net").textContent = formatCOP(sumIng - sumFijo - sumCasual);

  const filtered = monthTxs.filter(
    (t) => classFilter === "ALL" || t.classification === classFilter
  );
  const tbody = document.getElementById("transactions-tbody");
  tbody.innerHTML = "";

  if (!filtered.length) {
    tbody.innerHTML = `<tr><td colspan="6" class="py-8 text-center text-slate-500 text-xs">No hay registros en ${ym}.</td></tr>`;
    return;
  }

  filtered.forEach((tx) => {
    const acc = state.accounts.find((a) => String(a.id) === String(tx.accountId));
    const badgeMap = {
      FIJO: '<span class="px-2 py-0.5 rounded-md text-[10px] font-bold bg-indigo-500/15 text-indigo-300 border border-indigo-500/30">📌 FIJO</span>',
      CASUAL:
        '<span class="px-2 py-0.5 rounded-md text-[10px] font-bold bg-amber-500/15 text-amber-300 border border-amber-500/30">🍔 CASUAL</span>',
      INGRESO:
        '<span class="px-2 py-0.5 rounded-md text-[10px] font-bold bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">💰 INGRESO</span>',
    };

    const tr = document.createElement("tr");
    tr.className = "hover:bg-slate-800/40 transition";
    tr.innerHTML = `
      <td class="py-3 px-4 text-xs text-slate-400 whitespace-nowrap">${tx.date}</td>
      <td class="py-3 px-4">
        <span class="font-semibold text-white text-xs sm:text-sm">${tx.desc}</span>
        ${tx.origin ? `<span class="block text-[11px] text-emerald-400">Origen: ${tx.origin}</span>` : ""}
      </td>
      <td class="py-3 px-4 whitespace-nowrap">${badgeMap[tx.classification] || tx.classification}</td>
      <td class="py-3 px-4 text-xs text-slate-300 hidden sm:table-cell">${acc ? `${acc.icon} ${acc.name}` : "Cuenta"}</td>
      <td class="py-3 px-4 text-right font-bold whitespace-nowrap ${tx.type === "INGRESO" ? "text-emerald-400" : "text-slate-100"}">
        ${tx.type === "INGRESO" ? "+" : "-"}${formatCOP(tx.amount)}
      </td>
      <td class="py-3 px-4 text-center whitespace-nowrap">
        <button onclick="openEditTxModal(${tx.id})" class="px-2 py-1 rounded-lg bg-slate-800 hover:bg-indigo-500/20 text-indigo-300 text-xs font-semibold mr-1">Editar</button>
        <button onclick="deleteTxAction(${tx.id})" class="px-2 py-1 rounded-lg bg-slate-800 hover:bg-rose-500/20 text-rose-400 text-xs font-semibold">Borrar</button>
      </td>
    `;
    tbody.appendChild(tr);
  });
}

document.getElementById("login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const feedback = document.getElementById("auth-feedback");
  feedback.textContent = "Conectando...";
  try {
    const email = document.getElementById("login-email").value.trim();
    const password = document.getElementById("login-password").value;
    const data = await login(email, password);
    const user = data?.usuario || { email };
    saveUser(user);
    feedback.textContent = "";
    setLoggedInUI(true, user);
    await syncFromBackend();
  } catch (err) {
    feedback.textContent = err.message || "No se pudo iniciar sesión.";
  }
});

document.getElementById("btn-logout").addEventListener("click", () => {
  clearSession();
  saveUser(null);
  setLoggedInUI(false);
});

window.handleTransactionSubmit = async function (e) {
  e.preventDefault();
  const type = document.getElementById("tx-type").value;
  const desc = document.getElementById("tx-desc").value.trim();
  const amount = Number(document.getElementById("tx-amount").value);
  const accountId = document.getElementById("tx-account").value;
  const category = document.getElementById("tx-category").value;
  const date = document.getElementById("tx-date").value;
  const origin =
    type === "INGRESO" ? document.querySelector('input[name="tx-origin"]:checked').value : "";
  const classification =
    type === "INGRESO"
      ? "INGRESO"
      : document.querySelector('input[name="tx-class"]:checked').value;

  try {
    await createTransaction({
      cuenta_id: Number(accountId) || accountId,
      tipo_movimiento: type,
      clasificacion: classification === "INGRESO" ? "CASUAL" : classification,
      categoria: origin || category,
      descripcion: desc,
      monto: amount,
      fecha: date,
    });
    await syncFromBackend();
    e.target.reset();
    document.getElementById("tx-date").value = "2026-11-24";
    setTxType("GASTO");
    showToast("Movimiento guardado en tu cuenta.");
    switchPage("billetera");
  } catch (err) {
    showToast(err.message || "Error al guardar movimiento.", "warn");
  }
};

window.deleteTxAction = async function (id) {
  try {
    await deleteTransaction(id);
    await syncFromBackend();
    showToast("Movimiento eliminado.", "warn");
  } catch (err) {
    showToast(err.message || "No se pudo eliminar.", "warn");
  }
};

window.openEditTxModal = function (id) {
  const tx = state.transactions.find((t) => Number(t.id) === Number(id));
  if (!tx) return;
  document.getElementById("edit-tx-id").value = tx.id;
  document.getElementById("edit-tx-desc").value = tx.desc;
  document.getElementById("edit-tx-amount").value = tx.amount;
  document.getElementById("edit-tx-class").value = tx.classification;
  document.getElementById("edit-tx-date").value = tx.date;
  openModal("modal-edit-tx");
};

window.saveEditedTransaction = async function (e) {
  e.preventDefault();
  const id = Number(document.getElementById("edit-tx-id").value);
  const tx = state.transactions.find((t) => Number(t.id) === id);
  if (!tx) return;
  const newDesc = document.getElementById("edit-tx-desc").value.trim();
  const newAmount = Number(document.getElementById("edit-tx-amount").value);
  const newClass = document.getElementById("edit-tx-class").value;
  const newDate = document.getElementById("edit-tx-date").value;

  try {
    await deleteTransaction(id);
    await createTransaction({
      cuenta_id: Number(tx.accountId) || tx.accountId,
      tipo_movimiento: newClass === "INGRESO" ? "INGRESO" : "GASTO",
      clasificacion: newClass === "INGRESO" ? "CASUAL" : newClass,
      categoria: tx.category || "General",
      descripcion: newDesc,
      monto: newAmount,
      fecha: newDate,
    });
    closeModal("modal-edit-tx");
    await syncFromBackend();
    showToast("Movimiento actualizado.");
  } catch (err) {
    showToast(err.message || "No se pudo actualizar.", "warn");
  }
};

window.switchPage = function (pageName) {
  document.querySelectorAll(".page-section").forEach((s) => s.classList.add("hidden"));
  const target = document.getElementById(`page-${pageName}`);
  if (target) target.classList.remove("hidden");
  document.querySelectorAll(".nav-btn").forEach((b) => {
    const active = b.dataset.nav === pageName;
    b.className = active
      ? "nav-btn px-3 py-2 rounded-lg text-xs font-semibold transition flex items-center gap-1.5 bg-emerald-500/15 text-emerald-400"
      : "nav-btn px-3 py-2 rounded-lg text-xs font-semibold text-slate-400 hover:text-white transition flex items-center gap-1.5";
  });
  window.scrollTo({ top: 0, behavior: "smooth" });
};

window.setTxType = function (type) {
  document.getElementById("tx-type").value = type;
  const btnG = document.getElementById("btn-type-gasto");
  const btnI = document.getElementById("btn-type-ingreso");
  document.getElementById("classification-wrapper").classList.toggle("hidden", type === "INGRESO");
  document.getElementById("ingreso-origin-wrapper").classList.toggle("hidden", type !== "INGRESO");
  document.getElementById("tx-account-label").textContent =
    type === "GASTO" ? "💳 ¿Con qué se pagó?" : "🏦 ¿A qué cuenta entra?";
  if (type === "GASTO") {
    btnG.className =
      "py-2.5 rounded-lg text-sm font-bold bg-rose-500/20 text-rose-400 border border-rose-500/30 transition";
    btnI.className =
      "py-2.5 rounded-lg text-sm font-bold text-slate-400 hover:text-white transition";
  } else {
    btnI.className =
      "py-2.5 rounded-lg text-sm font-bold bg-emerald-500/20 text-emerald-400 border border-emerald-500/30 transition";
    btnG.className =
      "py-2.5 rounded-lg text-sm font-bold text-slate-400 hover:text-white transition";
  }
};

window.syncMonthSelectors = function (ym) {
  document.getElementById("home-month-select").value = ym;
  const [y, m] = ym.split("-");
  document.getElementById("filter-year").value = y;
  document.getElementById("filter-month").value = m;
  updateMascotState();
  renderTable();
};

window.openModal = (id) => document.getElementById(id)?.classList.remove("hidden");
window.closeModal = (id) => document.getElementById(id)?.classList.add("hidden");
window.openSloganModal = () => {
  document.getElementById("slogan-input").value = state.slogan || "";
  openModal("modal-slogan");
};
window.saveSlogan = (e) => {
  e.preventDefault();
  state.slogan = document.getElementById("slogan-input").value.trim();
  saveLocalExtras();
  document.getElementById("slogan-display").textContent =
    state.slogan || "Tu eslogan aquí — haz clic para editarlo";
  closeModal("modal-slogan");
  showToast("Eslogan guardado.");
};

window.handleAddAccount = (e) => {
  e.preventDefault();
  const group = document.getElementById("acc-group").value;
  const name = document.getElementById("acc-name").value.trim();
  const balance = Number(document.getElementById("acc-balance").value) || 0;
  const iconMap = { efectivo: "💵", digital: "📱", tarjeta: "💳" };
  state.accounts.push({ id: "acc-" + Date.now(), group, name, balance, icon: iconMap[group] || "💳" });
  renderAllFinancials();
  closeModal("modal-add-account");
  e.target.reset();
  showToast("Cuenta agregada en vista.");
};

window.handleAddGoal = (e) => {
  e.preventDefault();
  state.goals.push({
    id: "goal-" + Date.now(),
    name: document.getElementById("goal-name").value.trim(),
    category: document.getElementById("goal-category").value,
    term: document.getElementById("goal-term").value.trim(),
    accountId: document.getElementById("goal-account").value,
    targetAmount: Number(document.getElementById("goal-target").value),
    savedAmount: Number(document.getElementById("goal-saved").value) || 0,
  });
  saveLocalExtras();
  renderAllFinancials();
  closeModal("modal-add-goal");
  e.target.reset();
  showToast("Meta económica guardada.");
};

window.deleteGoal = (id) => {
  state.goals = state.goals.filter((g) => g.id !== id);
  saveLocalExtras();
  renderAllFinancials();
};

window.openDepositGoalModal = (id) => {
  const g = state.goals.find((x) => x.id === id);
  if (!g) return;
  document.getElementById("deposit-goal-id").value = g.id;
  document.getElementById("deposit-goal-info").textContent = `Abonando a ${g.name}`;
  openModal("modal-deposit-goal");
};

window.handleDepositGoal = (e) => {
  e.preventDefault();
  const id = document.getElementById("deposit-goal-id").value;
  const amount = Number(document.getElementById("deposit-goal-amount").value);
  const g = state.goals.find((x) => x.id === id);
  if (!g) return;
  g.savedAmount += amount;
  saveLocalExtras();
  renderAllFinancials();
  closeModal("modal-deposit-goal");
  showToast(`Abono de ${formatCOP(amount)} registrado.`);
};

window.handleAddDebt = (e) => {
  e.preventDefault();
  state.debts.push({
    id: "debt-" + Date.now(),
    creditor: document.getElementById("debt-creditor").value.trim(),
    type: document.getElementById("debt-type").value,
    term: document.getElementById("debt-term").value.trim(),
    monthlyQuota: Number(document.getElementById("debt-monthly").value) || 0,
    totalAmount: Number(document.getElementById("debt-total").value),
    paidAmount: Number(document.getElementById("debt-paid").value) || 0,
  });
  saveLocalExtras();
  renderAllFinancials();
  closeModal("modal-add-debt");
  e.target.reset();
  showToast("Deuda registrada.");
};

window.deleteDebt = (id) => {
  state.debts = state.debts.filter((d) => d.id !== id);
  saveLocalExtras();
  renderAllFinancials();
};

window.openPayDebtModal = (id) => {
  const d = state.debts.find((x) => x.id === id);
  if (!d) return;
  document.getElementById("pay-debt-id").value = d.id;
  document.getElementById("pay-debt-info").textContent = `Abonando a ${d.creditor}`;
  openModal("modal-pay-debt");
};

window.handlePayDebt = (e) => {
  e.preventDefault();
  const id = document.getElementById("pay-debt-id").value;
  const amount = Number(document.getElementById("pay-debt-amount").value);
  const d = state.debts.find((x) => x.id === id);
  if (!d) return;
  d.paidAmount = Math.min(d.totalAmount, d.paidAmount + amount);
  saveLocalExtras();
  renderAllFinancials();
  closeModal("modal-pay-debt");
  showToast("Abono a deuda registrado.");
};

window.openProfileModal = () => openModal("modal-profile");
function updateProfileUI() {
  const primaryGoal = state.goals[0];
  const name = primaryGoal ? primaryGoal.name : state.profile.goalName;
  const saved = primaryGoal ? primaryGoal.savedAmount : state.profile.goalSaved;
  const target = primaryGoal ? primaryGoal.targetAmount : state.profile.goalTarget;
  const pct = target > 0 ? Math.min(100, Math.round((saved / target) * 100)) : 0;
  document.getElementById("home-goal-name").textContent = name;
  document.getElementById("home-goal-saved-text").textContent = `Ahorrado: ${formatCOP(saved)}`;
  document.getElementById("home-goal-target-text").textContent = `Meta: ${formatCOP(target)} (${pct}%)`;
  document.getElementById("home-goal-bar").style.width = `${pct}%`;
  document.getElementById("home-user-aspiration").textContent = `"${state.profile.aspirations}"`;
}

window.saveUserProfile = (e) => {
  e.preventDefault();
  state.profile.role = document.getElementById("prof-role").value.trim();
  state.profile.monthlyIncome = Number(document.getElementById("prof-income").value);
  state.profile.goalTarget = Number(document.getElementById("prof-goal-target").value);
  state.profile.aspirations = document.getElementById("prof-aspirations").value.trim();
  saveLocalExtras();
  renderAllFinancials();
  closeModal("modal-profile");
  showToast("Perfil actualizado.");
};

window.generateDynamicAdvice = () => {
  const totalDebt = state.debts.reduce((s, d) => s + Math.max(0, d.totalAmount - d.paidAmount), 0);
  const totalGoals = state.goals.reduce((s, g) => s + g.savedAmount, 0);
  document.getElementById("ai-insights-list").innerHTML = `
    <div class="p-3 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-xs text-slate-200"><strong class="text-emerald-400">Metas:</strong> Llevas ${formatCOP(totalGoals)} ahorrados.</div>
    <div class="p-3 rounded-xl bg-rose-500/10 border border-rose-500/25 text-xs text-slate-200"><strong class="text-rose-400">Deudas:</strong> Pendiente por pagar ${formatCOP(totalDebt)}.</div>
  `;
};

window.handleAIChat = (e) => {
  e.preventDefault();
  const input = document.getElementById("ai-chat-input");
  const text = input.value.trim();
  if (!text) return;
  const box = document.getElementById("ai-chat-history");
  box.innerHTML += `<div class="bg-emerald-500/15 border border-emerald-500/30 rounded-xl p-2.5 text-emerald-100 ml-6"><strong>Tú:</strong> ${text}</div>`;
  box.innerHTML += `<div class="bg-slate-900 border border-slate-800 rounded-xl p-2.5 text-slate-200 mr-6"><strong class="text-emerald-400">FinanRu IA:</strong> Revisa tu balance mensual y prioriza deudas de mayor presión o menor saldo.</div>`;
  box.scrollTop = box.scrollHeight;
  input.value = "";
};

window.runPurchaseSimulator = async () => {
  const item = document.getElementById("sim-item").value.trim() || "Compra";
  const price = Number(document.getElementById("sim-price").value);
  const resBox = document.getElementById("sim-result");
  if (!price || price <= 0) return;
  try {
    const apiRes = await simulatePurchase({ monto_compra: price });
    resBox.classList.remove("hidden");
    resBox.textContent = `${item} (${formatCOP(price)}): ${apiRes?.mensaje || apiRes?.recomendacion || "Simulación lista."}`;
  } catch (_) {
    resBox.classList.remove("hidden");
    resBox.textContent = `Evaluando ${item} por ${formatCOP(price)}: verifica que no afecte tus gastos fijos ni cuotas.`;
  }
};

window.handleReceiptUpload = (e) => {
  const file = e.target.files[0];
  if (!file) return;
  const reader = new FileReader();
  reader.onload = (ev) => {
    document.getElementById("receipt-placeholder").classList.add("hidden");
    document.getElementById("receipt-preview-box").classList.remove("hidden");
    document.getElementById("receipt-preview-img").src = ev.target.result;
  };
  reader.readAsDataURL(file);
};

window.loadDemoReceipt = () => {
  document.getElementById("receipt-placeholder").classList.add("hidden");
  document.getElementById("receipt-preview-box").classList.remove("hidden");
  document.getElementById("receipt-preview-img").src =
    "https://placehold.co/400x250/1e293b/34d399?text=FACTURA+EJEMPLO%0ATOTAL:+$78.000+COP";
};

window.runReceiptOCR = () => {
  const beam = document.getElementById("scanner-line");
  beam.classList.remove("hidden");
  setTimeout(() => {
    beam.classList.add("hidden");
    setTxType("GASTO");
    document.getElementById("tx-desc").value = "Compra Factura";
    document.getElementById("tx-amount").value = 78000;
    document.getElementById("ocr-result-box").classList.remove("hidden");
  }, 900);
};

window.simulateSiriCommand = () => {
  const phrase = document.getElementById("siri-voice-input").value.trim();
  if (!phrase) return;
  const match = phrase.replace(/\./g, "").match(/(\d+)/);
  const amount = match ? Number(match[1]) : 20000;
  const isIncome = /recib|ingres|gan/i.test(phrase);
  setTxType(isIncome ? "INGRESO" : "GASTO");
  document.getElementById("tx-desc").value = `Voz: ${phrase}`;
  document.getElementById("tx-amount").value = amount;
  switchPage("registrar");
  showToast("Comando cargado en el formulario. Revisa y guarda.");
};

window.exportCSVBackup = () => {
  let csv = "FECHA,DESCRIPCION,TIPO,CLASIFICACION,MONTO_COP\n";
  state.transactions.forEach((t) => {
    csv += `${t.date},"${t.desc}",${t.type},${t.classification},${t.amount}\n`;
  });
  const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = "Respaldo_FinanRu.csv";
  a.click();
};

function showToast(message, type = "success") {
  const container = document.getElementById("toast-container");
  if (!container) return;
  const div = document.createElement("div");
  div.className = `px-4 py-3 rounded-xl border text-xs font-semibold shadow-xl ${
    type === "warn"
      ? "bg-amber-950/95 border-amber-500/40 text-amber-200"
      : "bg-slate-900/95 border-emerald-500/40 text-emerald-200"
  }`;
  div.textContent = message;
  container.appendChild(div);
  setTimeout(() => div.remove(), 3000);
}

loadLocalExtras();
if (getToken()) {
  setLoggedInUI(true, getSavedUser());
  syncFromBackend().catch(() => {
    clearSession();
    setLoggedInUI(false);
  });
} else {
  setLoggedInUI(false);
}