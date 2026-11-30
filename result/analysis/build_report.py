"""读取本次独立计算的JSON/NPZ，生成报告及逐项数值汇总。"""
import json
import sys
from datetime import datetime
import numpy as np
from openpyxl import load_workbook
from run_validation import HERE, ROOT, save, signature, digest


def read(q, name):
    return json.loads((HERE/q/f'{name}.json').read_text()), dict(np.load(HERE/q/f'{name}.npz'))


def difference(a, b, points):
    result = {}
    for field in ('T', 'C'):
        delta = abs(a[field]-b[field])
        result[field+'_max'] = float(delta.max())
        result[field+'_location'] = list(map(int, np.unravel_index(delta.argmax(),delta.shape)))
        result[field+'_paper'] = float(delta[np.ix_(points,[0,5,10,15,20])].max())
        result[field+'_rounded_changes'] = int(np.count_nonzero(np.round(a[field],4)!=np.round(b[field],4)))
    return result


def workbook_check(q, data):
    book = load_workbook(ROOT/f'result/{q}/result{q[1]}.xlsx',read_only=True,data_only=True)
    result = {}
    if q in ('Q1','Q2'):
        for field,sheet in [('T','温度'),('C','水分浓度')]:
            ws=book[sheet]
            result[field+'_radial_headers_correct']=bool(np.allclose([cell.value for cell in next(ws.iter_rows(min_row=1,max_row=1,min_col=2))],np.arange(21)/10,rtol=0,atol=1e-12))
            values=np.array(list(ws.values)[1:],float)
            expected=data[field][1:]
            result[field+'_shape']=list(values.shape)
            result[field+'_times_correct']=bool(np.array_equal(values[:,0],np.arange(1,len(expected)+1)))
            rounded=np.fromiter((round(float(v),4) for v in expected.flat),float).reshape(expected.shape)
            result[field+'_mismatches']=int(np.count_nonzero(values[:,1:]!=rounded))
            result[field+'_max_stored_difference']=float(np.max(abs(values[:,1:]-rounded)))
            result[field+'_format_errors']=sum(cell.number_format!='0.0000' for row in ws.iter_rows(min_row=2,min_col=2) for cell in row)
    else:
        ws=book.active
        rows=list(ws.values)[1:]
        seconds=data['seconds']
        c=data['C']
        if q=='Q4':
            seconds,c=seconds[1:],c[1:]
            import q4_model as q4
            inputs=q4.load_inputs()
            expected=[q4.physical_samples(v, inputs.radius(s,True)) for s,v in zip(seconds,c)]
        else:
            expected=c
        result['rows_correct']=len(rows)==len(seconds)
        result['columns_correct']=ws.max_column==(23 if q=='Q4' else 22)
        result['time_max_error']=max(abs(float(row[0])-s) for row,s in zip(rows,seconds))
        result['time_rounding_pass']=bool(result['time_max_error']<=5.0001e-5)
        result['mismatches']=sum((actual is not None if wanted is None else actual!=round(float(wanted),4)) for row,values in zip(rows,expected) for actual,wanted in zip(row[1:],values))
        result['format_errors']=sum(cell.number_format!='0.0000' for row in ws.iter_rows(min_row=2,min_col=2) for cell in row if cell.value is not None)
    book.close()
    return result


def profile_difference(a,b):
    """在共同的6/12/24小时和细网格归一化径向坐标上比较。"""
    result={}
    for field in ('T','C'):
        if field not in a or field not in b:
            continue
        maximum=0.
        common_maximum=0.
        for second in (21600,43200,86400):
            if second>min(a['seconds'][-1],b['seconds'][-1]):
                continue
            av=a[field][np.searchsorted(a['seconds'],second)]
            bv=b[field][np.searchsorted(b['seconds'],second)]
            intervals=np.gcd(len(av)-1,len(bv)-1)
            common_maximum=max(common_maximum,float(np.max(abs(av[::((len(av)-1)//intervals)]-bv[::((len(bv)-1)//intervals)]))))
            grid=np.linspace(0,1,max(len(av),len(bv)))
            av=np.interp(grid,np.linspace(0,1,len(av)),av)
            bv=np.interp(grid,np.linspace(0,1,len(bv)),bv)
            maximum=max(maximum,float(np.max(abs(av-bv))))
        result[field+'_profile_max']=maximum
        result[field+'_common_nodes_max']=common_maximum
    return result


def describe_workbook(result):
    if 'T_mismatches' in result:
        return (f"温度/含水率不一致单元格：{result['T_mismatches']}/{result['C_mismatches']}；"
                f"最大存储值差：{result['T_max_stored_difference']:.6g}℃/{result['C_max_stored_difference']:.6g} kg/kg；"
                f"时间及径向标题正确：{all(result[k] for k in result if k.endswith('_correct'))}；"
                f"数字格式错误：{result['T_format_errors']+result['C_format_errors']}。")
    return (f"行列数正确：{result['rows_correct'] and result['columns_correct']}；"
            f"含水率不一致单元格：{result['mismatches']}；数字格式错误：{result['format_errors']}；"
            f"时间最大存储差：{result['time_max_error']:.6g}秒，符合四位小数时间舍入：{result['time_rounding_pass']}。")


def main():
    checks=json.loads((HERE/'checks.json').read_text())
    summary={'checks':checks,'comparisons':{},'workbooks':{},'profile_differences':{}}
    summary['environment']={'python':sys.version,'numpy':np.__version__,
                            'generated_at':datetime.now().astimezone().isoformat(),
                            'analysis_code_sha256':{p.name:digest(p) for p in HERE.glob('*.py')},
                            'raw_attachment_sha256':digest(ROOT/'CUMCM2026Problems/A题/附件/附件1.xlsx')}
    lines=['# 四问模型检验报告','',
           '本报告由本目录检验代码和本次完整时段计算结果自动生成。范围为程序验证、输入链、离散收支、离散加密、阶段接续及终点检查。未开展物理参数敏感性分析或独立实验验证。','',
           '## 实施前准备与复现约定','',
           '当前Q1输入路径已指向result/pre，四问求解器已有必要观测/接续接口；本次直接调用这些接口，未改写求解器或正式工作簿。每组JSON记录代码、输入和正式结果的SHA256，NPZ保留未舍入对照数据。Q1/Q2比较每秒21个径向输出点，Q3比较60秒21点；不能把这些称为所有内部节点的场误差。Q4保留完整材料坐标剖面。','',
           '判据：水量累计残差以初始总量归一化，Q1–Q3取1e-8、Q4取1e-10；Q3/Q4细—中级终点变化同时不超过60秒和0.1%。这些是预设数值检查尺度，不是物理误差上界。所有基准与加密比较均使用未舍入值。','',
           '## 基础测试与输入核对','',
           '| 检查 | 本次结果 |','|---|---:|']
    labels={'Q2_tests_pass':'Q2：7项回归测试','Q3_tests_pass':'Q3：8项回归测试','Q4_tests_pass':'Q4：15项回归测试',
            'thomas_max_error':'三对角求解与独立矩阵求解最大差','Q1_equilibrium_T_max_error':'Q1均匀温度平衡最大误差/℃',
            'Q1_equilibrium_C_max_error':'Q1均匀含水率平衡最大误差/kg·kg⁻¹','Q2_equilibrium_T_max_error':'Q2均匀温度平衡最大误差/℃',
            'Q2_equilibrium_C_max_error':'Q2均匀含水率平衡最大误差/kg·kg⁻¹','interpolation_max_error_T_C':'原始插值与中间表的最大差（温度/含水率）'}
    for key,value in checks.items():
        if key!='signature': lines.append(f'| {labels[key]} | {value} |')
    lines += ['', 'Q2/Q3/Q4测试详细输出见各自tests.txt。插值差是每秒中间表与原始数据直接线性插值之差，处于五位小数舍入尺度；本次不把插值点作为新增实测数据。','']
    independent=json.loads((HERE/'独立终点与热平衡.json').read_text())
    summary['independent_audit']=independent
    lines += ['独立终点审计重新从首次跨阈值步的原左端状态求解到最终括区左端，核对实际生产轨迹；同时按收敛状态重建Q2热方程平衡。','']
    lines += [f"Q2热方程平衡相对残差：{independent['Q2_heat_equation_balance_relative']:.6g}；内部最小含水率：{independent['Q2_minimum_internal_moisture']:.10g} kg/kg。",'',
              '| 终点 | 左端最大含水率 | 右端最大含水率 | 括区宽度/s | 通过 |','|---|---:|---:|---:|---|']
    for q in ('Q3','Q4'):
        event=independent[q+'_event']
        lines.append(f"| {q} | {event['left_max']:.12g} | {event['right_max']:.12g} | {event['width_s']:.9g} | {event['passes']} |")
    lines += ['', '热方程检查只针对所采用的 $ρ c_pΔT$ 离散项，不表示完整焓守恒。诊断工具另有3项测试，覆盖人工注入的储量误差、非论文点局部差异和共同节点/插值差异区分。','']
    for q,pairs,points in [
        ('Q1',[('space_coarse','base'),('base','space_fine'),('time_coarse','base'),('base','time_fine')],[100,300,600,900,1200,1500,1800]),
        ('Q2',[('space_coarse','space_medium'),('space_medium','fine'),('time_coarse','time_medium'),('time_medium','fine'),('base','fine'),('base','tight')],[1800,3600,5400,7200,9000,10800])]:
        lines += [f'## {q} 数值检验','', '| 对照 | 温度输出点最大差/℃ | 含水率输出点最大差/kg·kg⁻¹ | 论文点温度差 | 论文点含水率差 | 四位小数变化数 T/C |','|---|---:|---:|---:|---:|---:|']
        comparisons={}
        for left,right in pairs:
            _,a=read(q,left); _,b=read(q,right)
            d=difference(a,b,points); comparisons[left+' / '+right]=d
            lines.append(f"| {left} / {right} | {d['T_max']:.8g} | {d['C_max']:.8g} | {d['T_paper']:.8g} | {d['C_paper']:.8g} | {d['T_rounded_changes']}/{d['C_rounded_changes']} |")
        summary['comparisons'][q]=comparisons
        base,data=read(q,'base')
        summary['workbooks'][q]=workbook_check(q,data)
        all_records=[json.loads(p.read_text()) for p in (HERE/q).glob('*.json')]
        residual=max(r['mass_balance'] for r in all_records)
        lines += ['',f'本问全部计算组最大累计水量相对残差：{residual:.6g}；1e-8判据：{residual<=1e-8}。', '基准工作簿核对：'+describe_workbook(summary['workbooks'][q]),'']
        if q=='Q1': lines += [f"Q1热方程累计收支最大相对残差：{max(r['heat_balance'] for r in all_records):.6g}。空间序列320/640/1280固定1/64秒；时间序列1/32、1/64、1/128秒固定640段。",'']
        else: lines += ['Q2空间序列80/160/320固定0.125秒；时间序列0.5/0.25/0.125秒固定320段。tight为同基准网格下Picard容差收紧100倍。热物性随含水率变化，水量检查不能替代含潜热和焓变化的完整能量守恒验证。','']
        if q=='Q1':
            _,raw=read(q,'raw_input')
            raw_check=workbook_check(q,raw)
            raw_delta=difference(data,raw,points)
            summary['Q1_raw_input_audit']={'workbook':raw_check,'difference':raw_delta}
            lines += ['### Q1输入精度与正式结果差异','',
                      '基准使用当前五位小数中间表。改为原始附件直接未舍入插值后，'+describe_workbook(raw_check),
                      f"两种输入的未舍入输出最大差：温度{raw_delta['T_max']:.6g}℃、含水率{raw_delta['C_max']:.6g} kg/kg；不足以解释旧工作簿全部差异。",'']
            _,four=read(q,'four_decimal_input')
            four_check=workbook_check(q,four)
            summary['Q1_four_decimal_input_audit']=four_check
            lines += ['补充历史四位小数环境输入对照：'+describe_workbook(four_check),
                      '本对照按原始附件逐秒插值后用Python round保留四位小数，再以当前求解器完整重算1800秒。','']
            if four_check['T_mismatches']==0 and four_check['C_mismatches']==0:
                lines += ['结论：旧Q1工作簿可由四位小数环境输入逐格复现；当前五位小数共享输入与旧表的差异已由这个受控对照解释。后续论文、基准和导出应统一输入精度口径。本次离散加密统一使用当前五位小数输入，原工作簿保持其原有数据。','']
    for q,names in [('Q3',['base','sampled','direct','space_medium','space_fine','time_coarse','time_fine','event_tight','harmonic80','harmonic160']),('Q4',[g+'_'+x for g in 'ABCD' for x in ['base','space_medium','time_medium']]+['D_space_fine','D_time_fine','D_joint','D_event_tight'])]:
        lines += [f'## {q} 长期计算与终点检验','', '| 方案 | N | 前期/后期步长/s | 结束时间/h | 最大水量相对残差 | 终点括区/s | 未舍入最大含水率 |','|---|---:|---:|---:|---:|---:|---:|']
        records={}
        for name in names:
            r,data=read(q,name); records[name]=r
            residual=r.get('mass_balance',r.get('max_mass_residual_relative'))
            width=np.diff(r['event_bracket_seconds'])[0]
            early=r.get('dt_3_to_4h_seconds',r.get('nominal_early_dt_s'))
            late=r.get('dt_after_4h_seconds',r.get('late_dt_s'))
            lines.append(f"| {name} | {r['cells']} | {early:g}/{late:g} | {r['finish_hours']:.9f} | {residual:.5g} | {width:.9g} | {r['max_final_moisture']:.12g} |")
        summary['comparisons'][q]=records
        baseline='base' if q=='Q3' else 'D_base'
        _,data=read(q,baseline); summary['workbooks'][q]=workbook_check(q,data)
        lines += ['', '基准正式工作簿核对：'+describe_workbook(summary['workbooks'][q]),'']
        pairs=[('sampled','base'),('direct','sampled'),('direct','base'),('space_fine','space_medium'),('time_fine','space_medium'),('event_tight','base')] if q=='Q3' else [('D_space_fine','D_space_medium'),('D_time_fine','D_time_medium'),('D_event_tight','D_base')]
        for left,right in pairs:
            delta=records[left]['finish_seconds']-records[right]['finish_seconds']
            lines.append(f'- {left} − {right}：{delta:.8f} s（相对后者{abs(delta)/records[right]["finish_seconds"]*100:.8f}%）。')
            if 'fine' in left:
                _,aa=read(q,left); _,bb=read(q,right)
                prof=profile_difference(aa,bb)
                summary['profile_differences'][q+' '+left+' / '+right]=prof
                passed=abs(delta)<=60 and abs(delta)/records[right]['finish_seconds']<=.001
                lines.append(f"  终点变化判据通过：{passed}；6/12/24小时含水率共同节点最大差{prof['C_common_nodes_max']:.6g} kg/kg；包含粗网格线性重建的全比较网格最大差{prof['C_profile_max']:.6g} kg/kg。")
        if q=='Q3': lines += ['', 'base为四位小数21点重启；sampled为未舍入21点插值；direct为未舍入内部网格接续。sampled−base隔离舍入影响，direct−sampled隔离重建影响。空间比较按各自网格重算Q2，因此表示全链路空间影响；时间比较也重算相应Q2历史。harmonic仅为离散方法诊断，不是新增物理模型。','']
        else:
            lines += ['', '| 离散方案 | B−A/h | D−C/h | C−A/h | D−B/h | 交互/h |','|---|---:|---:|---:|---:|---:|']
            for name in ['base','space_medium','time_medium']:
                a,b,c,d=[records[g+'_'+name]['finish_hours'] for g in 'ABCD']
                lines.append(f'| {name} | {b-a:.8f} | {d-c:.8f} | {c-a:.8f} | {d-b:.8f} | {d-c-b+a:.8f} |')
            lines += ['', 'A/B为附录3物性，C/D为附录4物性；A/C固定半径，B/D使用附件2收缩。附录切换改变整套物性，表中不能解读为单独D的影响。D组三级加密与联合加密检查主结果，A/B/C各完成一次空间及时间加密。',
                      'D组空间剖面在共同节点与全比较网格上得到不同的最大差。全比较网格差值包含节点间重建误差，不能直接全部归因于共同节点上的求解误差；对局部剖面精度的判断应同时保留这两个指标。','']
    unchanged=all(digest==signature().get(path) for path,digest in checks['signature'].items() if path!='result/analysis/run_validation.py')
    summary['inputs_and_production_unchanged']=unchanged
    lines += ['## 结论与使用边界','',f'输入、生产求解代码及正式结果指纹与启动时一致：{unchanged}。','',
              '本次各组均完整求解其规定时段，不采用短窗口结果代替完整时段验证。守恒残差证明所采用离散方程的收支一致；平衡态与回归测试证明有限测试范围内的实现一致性。加密差值不能直接当成严格误差上界，四位小数格式不能代表四位小数准确。','',
              '本次未进行独立解析瞬态解检验、完整物理能量闭合或真实实验验证；未实施物理参数扰动。暂不报告GCI：需要确认比较目标处于渐近收敛区，最大范数差值位置变化尤其不能直接用于宣称严格网格无关。','',
              '## 复现','', '在项目根目录依次运行（Q1可独立运行）：','', '```bash',
              '.venv/bin/python -B result/analysis/run_validation.py --question checks',
              '.venv/bin/python -B result/analysis/run_validation.py --question Q1',
              '.venv/bin/python -B result/analysis/run_validation.py --question Q2',
              '.venv/bin/python -B result/analysis/run_validation.py --question Q3',
              '.venv/bin/python -B result/analysis/run_validation.py --question Q4',
              '.venv/bin/python -B result/analysis/audit_events.py',
              '.venv/bin/python -B result/analysis/audit_q1_input.py',
              '.venv/bin/python -B result/analysis/audit_q1_input.py --decimals 4',
              ".venv/bin/python -B -m unittest discover -s result/analysis -p 'test_*.py' -v",
              '.venv/bin/python -B result/analysis/build_report.py','```','']
    conclusions=['## 检验结论摘要','',
                 '| 问题 | 本次结论 |','|---|---|']
    q1_check=summary['workbooks']['Q1']
    conclusions.append(f"| Q1 | 当前输入下，正式结果温度有{q1_check['T_mismatches']}格、含水率有{q1_check['C_mismatches']}格未复现至四位小数；输入精度对照和三级加密见正文。 |")
    four_check=summary['Q1_four_decimal_input_audit']
    if four_check['T_mismatches']==0 and four_check['C_mismatches']==0:
        conclusions[-1]=f"| Q1 | 旧表由历史四位小数环境输入逐格复现；当前五位小数输入引起{q1_check['T_mismatches']}/{q1_check['C_mismatches']}个温度/含水率末位差异。输入口径差异已定位。 |"
    q2_delta=summary['comparisons']['Q2']['base / fine']
    location=q2_delta['C_location']
    conclusions.append(f"| Q2 | 基准工作簿复现；当前基准与更细参考的最大含水率差为{q2_delta['C_max']:.6g} kg/kg，位于{location[0]}秒、r={location[1]/10:g}厘米。不能宣称全时空四位小数稳定。 |")
    for q,space_a,space_b,time_a,time_b in [('Q3','space_fine','space_medium','time_fine','space_medium'),('Q4','D_space_fine','D_space_medium','D_time_fine','D_time_medium')]:
        r=summary['comparisons'][q]
        sd=abs(r[space_a]['finish_seconds']-r[space_b]['finish_seconds'])
        td=abs(r[time_a]['finish_seconds']-r[time_b]['finish_seconds'])
        passed=sd<=60 and td<=60 and sd/r[space_b]['finish_seconds']<=.001 and td/r[time_b]['finish_seconds']<=.001
        conclusions.append(f'| {q} | 细—中级空间/时间终点差为{sd:.5f}/{td:.5f}秒；预设终点稳定性判据{ "通过" if passed else "未通过" }。 |')
    conclusions += ['', '以上结论只针对本次检验对象和离散尺度。物理参数敏感性及实验验证尚未进行。','']
    lines[2:2]=conclusions
    save(HERE/'汇总数据.json',summary)
    (HERE/'模型检验报告.md').write_text('\n'.join(lines))


if __name__=='__main__': main()
