FinanRu — Control Financiero Inteligente

Aplicación web de control financiero personal diseñada para gestionar liquidez, ingresos, gastos fijos y casuales, metas de ahorro, deudas y análisis mensual con apoyo de asesoría y simulación financiera.

Características principales

Autenticación y sesión: inicio de sesión conectado a la API mediante token de acceso y gestión de sesión en el navegador.

Panel de inicio y termómetro mensual: resumen de dinero disponible, ahorro en metas, deudas pendientes, balance neto y indicador visual del estado financiero del mes.

Billetera, metas y deudas: organización de cuentas (efectivo, billeteras digitales y tarjetas/bancos), seguimiento de metas económicas y control de deudas con abonos.

Registro de movimientos y facturas: alta de ingresos (con origen) y gastos (fijos o casuales, indicando medio de pago), junto con escáner de facturas y respaldo/exportación en formato .CSV.

Tabla mensual: consulta filtrable por año, mes y clasificación con edición y eliminación de movimientos.

Asesor IA y comandos de voz: recomendaciones financieras, simulador de compras y módulo de comandos de voz.

.
├── backend/          # API REST (FastAPI) y lógica de negocio / base de datos
├── frontend/
│   ├── index.html    # Interfaz principal con Tailwind CSS
│   ├── css/
│   │   └── styles.css
│   └── js/
│       ├── api.js    # Cliente HTTP y manejo de sesión/token
│       └── app.js    # Lógica de vista, estado y sincronización con la API
└── README.md
