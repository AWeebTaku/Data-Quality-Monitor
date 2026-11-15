import Form from "../dataset-form";
import { createDataset } from "../actions";
export default function New() {
  return (<><a className="crumb" href="/">All datasets</a><h1 style={{ marginBottom: 24 }}>New dataset</h1><Form action={createDataset} submit="Create dataset" cancel="/" /></>);
}
