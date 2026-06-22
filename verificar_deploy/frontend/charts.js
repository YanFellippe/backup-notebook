const CORES = {
    usuario: '#ff6384',
    deploy: '#36a2eb',
    indeterminado: '#ffce56'
};

function corPorLabel(label) {
    if (label === 'Usuário') return CORES.usuario;
    if (label === 'Deploy') return CORES.deploy;
    return CORES.indeterminado;
}

// --- Coleta ---

async function iniciarColeta() {
    const btn = document.getElementById('btnColeta');
    const status = document.getElementById('statusColeta');
    btn.disabled = true;
    btn.textContent = 'Coletando...';
    status.textContent = 'Iniciando coleta...';

    try {
        const resp = await fetch('/api/iniciar-coleta', { method: 'POST' });
        const data = await resp.json();
        if (!resp.ok) {
            status.textContent = data.msg;
            btn.disabled = false;
            btn.textContent = 'Iniciar Coleta';
            return;
        }
        pollingStatus();
    } catch (e) {
        status.textContent = 'Erro ao iniciar coleta.';
        btn.disabled = false;
        btn.textContent = 'Iniciar Coleta';
    }
}

function pollingStatus() {
    const btn = document.getElementById('btnColeta');
    const status = document.getElementById('statusColeta');

    const interval = setInterval(async () => {
        try {
            const resp = await fetch('/api/status');
            const data = await resp.json();
            status.textContent = data.progresso || '';

            if (data.erro) {
                status.textContent = 'Erro: ' + data.erro;
                clearInterval(interval);
                btn.disabled = false;
                btn.textContent = 'Iniciar Coleta';
            }

            if (data.finalizado && !data.rodando) {
                clearInterval(interval);
                btn.disabled = false;
                btn.textContent = 'Iniciar Coleta';
                // Recarrega os gráficos e tabelas
                carregarDados().then(renderAll);
                carregarVerificacao();
            }
        } catch (e) {
            // ignora erros de polling
        }
    }, 2000);
}

// --- Gráficos ---

let charts = {};

async function carregarDados() {
    const resp = await fetch('dados.json');
    if (!resp.ok) return null;
    return resp.json();
}

function destroyCharts() {
    Object.values(charts).forEach(c => c.destroy());
    charts = {};
}

function renderPizza(dados) {
    charts.pizza = new Chart(document.getElementById('chartPizza'), {
        type: 'doughnut',
        data: {
            labels: dados.labels,
            datasets: [{
                data: dados.values,
                backgroundColor: dados.labels.map(corPorLabel)
            }]
        },
        options: {
            responsive: true,
            plugins: {
                legend: { position: 'bottom', labels: { color: '#eee' } }
            }
        }
    });
}

function renderTopSoftwares(dados) {
    charts.topSw = new Chart(document.getElementById('chartTopSw'), {
        type: 'bar',
        data: {
            labels: dados.labels,
            datasets: [{
                label: 'Instalações',
                data: dados.values,
                backgroundColor: CORES.usuario
            }]
        },
        options: {
            indexAxis: 'y',
            responsive: true,
            plugins: { legend: { display: false } },
            scales: {
                x: { ticks: { color: '#eee' } },
                y: { ticks: { color: '#eee', font: { size: 10 } } }
            }
        }
    });
}

function renderTopMaquinas(dados) {
    charts.topMaq = new Chart(document.getElementById('chartTopMaq'), {
        type: 'bar',
        data: {
            labels: dados.labels,
            datasets: [{
                label: 'Softwares do usuário',
                data: dados.values,
                backgroundColor: CORES.deploy
            }]
        },
        options: {
            indexAxis: 'y',
            responsive: true,
            plugins: { legend: { display: false } },
            scales: {
                x: { ticks: { color: '#eee' } },
                y: { ticks: { color: '#eee', font: { size: 10 } } }
            }
        }
    });
}

function renderTimeline(dados) {
    charts.timeline = new Chart(document.getElementById('chartTimeline'), {
        type: 'line',
        data: {
            labels: dados.labels,
            datasets: [
                { label: 'Usuário', data: dados.usuario, borderColor: CORES.usuario, fill: false },
                { label: 'Deploy', data: dados.deploy, borderColor: CORES.deploy, fill: false },
                { label: 'Indeterminado', data: dados.indeterminado, borderColor: CORES.indeterminado, fill: false }
            ]
        },
        options: {
            responsive: true,
            plugins: { legend: { labels: { color: '#eee' } } },
            scales: {
                x: { ticks: { color: '#eee', maxRotation: 45 } },
                y: { ticks: { color: '#eee' } }
            }
        }
    });
}

function renderAll(dados) {
    if (!dados) {
        document.getElementById('subtitle').textContent = 'Nenhum dado disponível. Inicie uma coleta.';
        return;
    }
    destroyCharts();
    document.getElementById('subtitle').textContent =
        `Total de registros analisados: ${dados.total.toLocaleString('pt-BR')}`;
    renderPizza(dados.pizza);
    renderTopSoftwares(dados.top_softwares_usuario);
    renderTopMaquinas(dados.top_maquinas_usuario);
    renderTimeline(dados.timeline);
}

// Carrega dados existentes ao abrir
carregarDados().then(renderAll);

// Carrega tabelas de verificação global
carregarVerificacao();

async function carregarVerificacao() {
    try {
        const resp = await fetch('/api/verificacao-global');
        if (!resp.ok) return;
        const data = await resp.json();
        renderTabelas(data);
    } catch (e) {
        // Sem dados ainda
    }
}

function renderTabelas(data) {
    document.getElementById('secaoTabelas').style.display = 'block';

    // Obrigatórios — cobertura por máquina
    const tbObrig = document.getElementById('tabelaObrigatorios');
    tbObrig.innerHTML = data.obrigatorios.map(item => {
        const corBadge = item.percentual >= 80 ? 'badge-ok' : item.percentual >= 50 ? 'badge-extra' : 'badge-missing';
        return `
            <tr>
                <td>${item.name}</td>
                <td>${item.maquinas_com}</td>
                <td>${item.total_maquinas}</td>
                <td><span class="badge ${corBadge}">${item.percentual}%</span></td>
            </tr>
        `;
    }).join('');

    // Resumo por tipo/categoria
    const tbResumo = document.getElementById('tabelaResumo');
    tbResumo.innerHTML = data.resumo_tipos.map(item => `
        <tr>
            <td>${item.category || '—'}</td>
            <td>${item.softwares_distintos}</td>
            <td>${item.total_instalacoes}</td>
        </tr>
    `).join('');
}
