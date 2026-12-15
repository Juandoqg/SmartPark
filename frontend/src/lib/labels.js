export const ROLE_LABELS = { user: "Usuario", manager: "Gestor", admin: "Administrador" };
export const MANAGER_ROLES = ["manager", "admin"];

export const SPACE_STATUS = {
  available: "Disponible",
  occupied: "Ocupado",
  reserved: "Reservado",
  out_of_service: "Fuera de servicio",
};
export const SPACE_COLORS = { available: "teal", occupied: "orange", reserved: "violet", out_of_service: "gray" };

export const VEHICLE_TYPES = [
  { value: "carro", label: "Carro" },
  { value: "moto", label: "Moto" },
  { value: "bicicleta", label: "Bicicleta" },
];

export const RESERVATION_STATUS = {
  pending: "Pendiente",
  confirmed: "Confirmada",
  completed: "Usada",
  no_show: "No usada",
  cancelled: "Cancelada",
};
export const RESERVATION_COLORS = { pending: "yellow", confirmed: "blue", completed: "teal", no_show: "orange", cancelled: "red" };

// `expired` is the pre-S27 name of `no_show`; old payloads still render as "No usada".
export function reservationStatus(status) {
  return status === "expired" ? "no_show" : status;
}

export const SESSION_STATUS = { active: "Activa", completed: "Completada" };
export const SESSION_COLORS = { active: "blue", completed: "teal" };

export const PAYMENT_STATUS = { paid: "Pagado", pending: "Pendiente", failed: "Fallido" };
export const PAYMENT_COLORS = { paid: "teal", pending: "yellow", failed: "red" };
export const PAYMENT_METHODS = [
  { value: "cash", label: "Efectivo" },
  { value: "card", label: "Tarjeta" },
  { value: "transfer", label: "Transferencia" },
];

export const DAYS = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"];
export const EVENT_TYPES = [
  "session.entry", "session.exit", "reservation.created", "reservation.confirmed",
  "reservation.cancelled", "reservation.no_show", "reservation.completed", "payment.registered",
];
