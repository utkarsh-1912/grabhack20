import PRDetails from '@/components/PRDetails';

export default async function PRPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <PRDetails id={id} />;
}
