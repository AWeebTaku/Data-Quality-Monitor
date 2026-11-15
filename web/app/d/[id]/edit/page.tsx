import Form from "../../../dataset-form";
import { updateDataset } from "../../../actions";
import { get } from "../../../api";

export default async function Edit({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const initial = await get<Record<string, any>>(`/datasets/${id}`);
  return (<><a className="crumb" href={`/d/${id}`}>{initial.name}</a><h1>Edit settings</h1>
    <p className="sub" style={{ marginBottom: 24 }}>Past runs are kept. Reset history on the dataset page starts thresholds and the drift reference over.</p>
    <Form action={updateDataset.bind(null, Number(id))} datasetId={Number(id)} initial={initial} submit="Save changes" cancel={`/d/${id}`} /></>);
}
