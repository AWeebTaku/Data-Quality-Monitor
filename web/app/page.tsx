import { get, Dataset } from "./api";
import { StatusBadges, When } from "./ui";

export default async function Home() {
  const ds = await get<Dataset[]>("/datasets");
  return (<>
    <div className="page-head">
      <div><h1>Datasets</h1><p className="sub">{ds.length ? `${ds.length} monitored` : "Nothing monitored yet."}</p></div>
      {ds.length > 0 && <a className="btn primary" href="/new">New dataset</a>}
    </div>
    {ds.length === 0 ? (
      <div className="empty"><p>Add a dataset to start checking it for missing values, duplicates, schema changes and drift. You can connect a PostgreSQL table, upload files, or run the checks on your own machine.</p><a className="btn primary" href="/new">New dataset</a></div>
    ) : (
      <table className="tbl"><thead><tr><th>Name</th><th>Status</th><th className="num hide-sm">Rows</th><th className="hide-sm">Last run</th></tr></thead><tbody>
        {ds.map(d => (<tr key={d.id}>
          <td><a className="name" href={`/d/${d.id}`} title={d.name}>{d.name}</a><span className="meta show-sm"><When at={d.at} /></span></td>
          <td><StatusBadges d={d} /></td>
          <td className="num hide-sm">{d.rows?.toLocaleString() ?? "-"}{d.sampled && <span className="mut sample-tag"> sample</span>}</td>
          <td className="hide-sm"><When at={d.at} /></td>
        </tr>))}
      </tbody></table>
    )}
  </>);
}
