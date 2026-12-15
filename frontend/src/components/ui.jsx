import { Alert, Badge, Center, Group, Loader, Paper, Table, Text, Title } from "@mantine/core";

export function PageHeader({ title, description, actions }) {
  return (
    <Group justify="space-between" align="flex-end" wrap="wrap" gap="md">
      <div>
        <Title order={2}>{title}</Title>
        {description ? <Text c="dimmed" size="sm" mt={4}>{description}</Text> : null}
      </div>
      {actions}
    </Group>
  );
}

export function Panel({ title, description, actions, children }) {
  return (
    <Paper withBorder radius="md" p="lg">
      {title ? (
        <Group justify="space-between" align="flex-start" wrap="wrap" gap="sm" mb="md">
          <div>
            <Title order={4}>{title}</Title>
            {description ? <Text size="sm" c="dimmed">{description}</Text> : null}
          </div>
          {actions}
        </Group>
      ) : null}
      {children}
    </Paper>
  );
}

// Renders an useAsync result: error, loading, or the data.
export function Async({ state, children }) {
  if (state.error) {
    return <Alert color="red" variant="light" title="No se pudieron cargar los datos">{state.error.message}</Alert>;
  }
  if (state.loading) return <Center py="xl"><Loader size="sm" /></Center>;
  return children(state.data);
}

export function StatusBadge({ value, labels, colors = {} }) {
  return (
    <Badge variant="light" color={colors[value] ?? "gray"} radius="sm">
      {labels?.[value] ?? value ?? "—"}
    </Badge>
  );
}

export function Kpi({ label, value, hint, color = "teal" }) {
  return (
    <Paper withBorder radius="md" p="md">
      <Text size="sm" c="dimmed">{label}</Text>
      <Text fz={30} fw={700} c={`${color}.7`} lh={1.2} mt={4}>{value}</Text>
      {hint ? <Text size="xs" c="dimmed" mt={4}>{hint}</Text> : null}
    </Paper>
  );
}

// Table with Spanish column labels from `columns`; numeric columns align right.
export function DataTable({ rows, columns, empty = "Sin resultados para estos filtros." }) {
  if (!rows.length) return <Text c="dimmed" ta="center" py="lg">{empty}</Text>;

  return (
    <Table.ScrollContainer minWidth={520}>
      <Table striped highlightOnHover withTableBorder verticalSpacing="sm">
        <Table.Thead>
          <Table.Tr>
            {columns.map((column) => (
              <Table.Th key={column.key} ta={column.numeric ? "right" : undefined}>{column.label}</Table.Th>
            ))}
          </Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          {rows.map((row, index) => (
            <Table.Tr key={row.id ?? index}>
              {columns.map((column) => (
                <Table.Td key={column.key} ta={column.numeric ? "right" : undefined}>
                  {column.render ? column.render(row) : (row[column.key] ?? "—")}
                </Table.Td>
              ))}
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
    </Table.ScrollContainer>
  );
}

export function ShortId({ id }) {
  return id ? <Text component="code" size="xs" title={id}>{String(id).slice(-6)}</Text> : "—";
}
