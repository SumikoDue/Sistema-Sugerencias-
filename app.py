import os
from datetime import datetime
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, session, flash
import psycopg
from psycopg.rows import dict_row

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "cambia-esta-clave-en-produccion")

ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "sopex123")

DB_URL = os.environ.get("DATABASE_URL") or os.environ.get("SQL_CONN_STR", "")


def get_db_connection():
    if not DB_URL:
        raise RuntimeError(
            "Falta configurar DATABASE_URL (o SQL_CONN_STR) con la cadena de conexión a PostgreSQL."
        )
    return psycopg.connect(DB_URL)


def calcular_fy(fecha_str: str) -> str:
    fecha = datetime.strptime(fecha_str, "%Y-%m-%d")
    fy_num = fecha.year + 1 if fecha.month >= 10 else fecha.year
    return f"FY{str(fy_num)[-2:]}"


def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get("is_admin"):
            return redirect(url_for("admin_login"))
        return f(*args, **kwargs)
    return decorated


def mapear_fila_admin(r: dict) -> dict:
    fecha_val = r["fecha_registro"]
    fecha_iso = fecha_val.strftime("%Y-%m-%d") if hasattr(fecha_val, "strftime") else str(fecha_val or "")
    return {
        "Id": r["id"],
        "Idioma": r["idioma"],
        "Fecha_Registro": fecha_val,
        "Fecha_ISO": fecha_iso,
        "Numero_SAP": r["numero_sap"],
        "Area_Estacion": r["area_estacion"],
        "Departamento": r["departamento"],
        "Reducir_Eliminar": r["reducir_eliminar"],
        "Titulo_Idea": r["titulo_idea"],
        "Situacion_Act": r["situacion_act"],
        "Idea_Beneficiio": r["idea_beneficiio"],
        "Nombre_completo": r["nombre_completo"],
        "Aprobada": r["aprobada"],
        "Razon": r["razon"] or "",
        "Implementada": r["implementada"] or "",
        "Responsable": r["responsable"] or "",
        "Departamento_Admin": r["departamento_admin"] or "",
        "Monto_100": bool(r.get("monto_100")),
        "Monto_200": bool(r.get("monto_200")),
        "Monto_300": bool(r.get("monto_300")),
        "Monto_1000": bool(r.get("monto_1000")),
        "Pagado": bool(r.get("pagado")),
        "Pago_Opciones": r.get("pago_opciones") or "",
        "Notas_Pago": r.get("notas_pago") or "",
        "Anio_Fiscal": r["anio_fiscal"],
    }


@app.context_processor
def inject_lang():
    return {
        "lang": session.get("lang", "es"),
        "lang_chosen": "lang" in session,
    }


@app.route("/set-lang/<lang>")
def set_lang(lang):
    session["lang"] = "en" if lang == "en" else "es"
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return ("", 204)
    next_url = request.args.get("next") or request.referrer or url_for("index")
    return redirect(next_url)


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        clave = request.form.get("password", "")
        if clave == ADMIN_PASSWORD:
            session["is_admin"] = True
            return redirect(url_for("admin_panel"))
        flash("Contraseña incorrecta.", "error")
    return render_template("admin_login.html")


@app.route("/admin/panel")
@admin_required
def admin_panel():
    with get_db_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute("SELECT * FROM sugerencias ORDER BY id DESC")
            rows = [mapear_fila_admin(r) for r in cur.fetchall()]
    return render_template("admin_panel.html", sugerencias=rows)


@app.route("/admin/insert", methods=["POST"])
@admin_required
def admin_insert():
    data = request.form
    fecha = data["fecha_registro"]
    fy = calcular_fy(fecha)
    pago_opciones = ", ".join(request.form.getlist("pago_opciones"))
    notas_pago = data.get("notas_pago", "").strip()

    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO sugerencias (
                    idioma, fecha_registro, numero_sap, area_estacion,
                    departamento, reducir_eliminar, titulo_idea,
                    situacion_act, idea_beneficiio, nombre_completo,
                    aprobada, razon, implementada, responsable, departamento_admin,
                    monto_100, monto_200, monto_300, monto_1000, pagado,
                    pago_opciones, notas_pago, anio_fiscal
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    data["idioma"], fecha, data["numero_sap"], data["area_estacion"],
                    data["departamentos_idea"], data["reducir_eliminar"], data["titulo_idea"],
                    data["situacion_actual"], data["idea_beneficio"], data["nombre_completo"],
                    data.get("aprobada", "Pendiente"), data.get("razon", ""),
                    data.get("implementada", ""), data.get("responsable", ""),
                    data.get("departamento_admin", ""),
                    bool(data.get("monto_100") == "on"),
                    bool(data.get("monto_200") == "on"),
                    bool(data.get("monto_300") == "on"),
                    bool(data.get("monto_1000") == "on"),
                    bool(data.get("pagado") == "on"),
                    pago_opciones,
                    notas_pago,
                    fy,
                ),
            )
        conn.commit()

    flash("Registro insertado correctamente.", "success")
    return redirect(url_for("admin_panel"))


@app.route("/admin/update/<int:sug_id>", methods=["POST"])
@admin_required
def admin_update(sug_id):
    data = request.form
    fecha = data.get("fecha_registro", "").strip()
    fy_sql = ""
    extra_params = []

    if fecha:
        fy_sql = ", anio_fiscal = %s"
        extra_params.append(calcular_fy(fecha))

    pago_opciones = ", ".join(request.form.getlist("pago_opciones"))
    notas_pago = data.get("notas_pago", "").strip()

    with get_db_connection() as conn:
        with conn.cursor() as cur:
            query = f"""
                UPDATE sugerencias
                SET idioma = %s,
                    fecha_registro = COALESCE(NULLIF(%s, '')::date, fecha_registro),
                    numero_sap = %s,
                    area_estacion = %s,
                    departamento = %s,
                    reducir_eliminar = %s,
                    titulo_idea = %s,
                    situacion_act = %s,
                    idea_beneficiio = %s,
                    nombre_completo = %s,
                    aprobada = %s,
                    razon = %s,
                    implementada = %s,
                    responsable = %s,
                    departamento_admin = %s,
                    monto_100 = %s,
                    monto_200 = %s,
                    monto_300 = %s,
                    monto_1000 = %s,
                    pagado = %s,
                    pago_opciones = %s,
                    notas_pago = %s
                    {fy_sql}
                WHERE id = %s
            """
            params = [
                data.get("idioma", "Español"),
                fecha,
                data.get("numero_sap", ""),
                data.get("area_estacion", ""),
                data.get("departamentos_idea", ""),
                data.get("reducir_eliminar", ""),
                data.get("titulo_idea", ""),
                data.get("situacion_actual", ""),
                data.get("idea_beneficio", ""),
                data.get("nombre_completo", ""),
                data.get("aprobada", "Pendiente"),
                data.get("razon", ""),
                data.get("implementada", ""),
                data.get("responsable", ""),
                data.get("departamento_admin", ""),
                bool(data.get("monto_100") == "on"),
                bool(data.get("monto_200") == "on"),
                bool(data.get("monto_300") == "on"),
                bool(data.get("monto_1000") == "on"),
                bool(data.get("pagado") == "on"),
                pago_opciones,
                notas_pago,
            ] + extra_params + [sug_id]

            cur.execute(query, params)
        conn.commit()

    flash("Registro modificado correctamente.", "success")
    return redirect(url_for("admin_panel"))


@app.route("/admin/delete/<int:sug_id>", methods=["POST"])
@admin_required
def admin_delete(sug_id):
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM sugerencias WHERE id = %s", (sug_id,))
        conn.commit()

    flash("Registro eliminado.", "success")
    return redirect(url_for("admin_panel"))


@app.route("/admin/charts")
@admin_required
def admin_charts():
    fy = request.args.get("fy", "")
    where_sql = "WHERE anio_fiscal = %s" if fy else ""
    params = (fy,) if fy else ()

    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(f"SELECT aprobada, COUNT(*) FROM sugerencias {where_sql} GROUP BY aprobada", params)
            aprobada_data = dict(cur.fetchall())

            cur.execute(
                f"SELECT COALESCE(NULLIF(implementada, ''), 'Sin estatus'), COUNT(*) "
                f"FROM sugerencias {where_sql} GROUP BY COALESCE(NULLIF(implementada, ''), 'Sin estatus')",
                params,
            )
            implementada_data = dict(cur.fetchall())

            cur.execute(
                f"SELECT reducir_eliminar, departamento, COUNT(*) "
                f"FROM sugerencias {where_sql} GROUP BY reducir_eliminar, departamento",
                params,
            )
            desperdicios_rows = [
                {"categoria": r[0], "departamento": r[1], "total": r[2]}
                for r in cur.fetchall()
            ]

            extra_filter = "AND aprobada = 'Si'" if fy else "WHERE aprobada = 'Si'"
            cur.execute(
                f"""
                SELECT TO_CHAR(fecha_registro, 'YYYY-MM') AS mes, COUNT(*) AS total
                FROM sugerencias
                {where_sql} {extra_filter}
                GROUP BY TO_CHAR(fecha_registro, 'YYYY-MM')
                ORDER BY mes
                """,
                params,
            )
            mes_rows = [{"mes": r[0], "total": r[1]} for r in cur.fetchall()]

    return render_template(
        "admin_charts.html",
        fy_seleccionado=fy,
        aprobada_data=aprobada_data,
        implementada_data=implementada_data,
        desperdicios_rows=desperdicios_rows,
        mes_rows=mes_rows,
    )


@app.route("/usuario")
def user_menu():
    return render_template("user_menu.html")


@app.route("/usuario/estatus", methods=["GET", "POST"])
def user_status():
    sap = request.values.get("sap", "").strip()
    resultados = []
    if sap:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT aprobada, titulo_idea, fecha_registro, razon, implementada
                    FROM sugerencias
                    WHERE numero_sap = %s
                    ORDER BY fecha_registro DESC
                    """,
                    (sap,),
                )
                resultados = cur.fetchall()
    return render_template("user_status.html", sap=sap, resultados=resultados)


@app.route("/usuario/nueva-idea", methods=["GET", "POST"])
def user_form():
    es_en = session.get("lang") == "en"
    if request.method == "POST":
        deptos = request.form.getlist("departamentos_idea")
        desperdicios = request.form.getlist("reducir_eliminar")
        idioma_form = request.form.get("idioma", "").strip() or ("English" if es_en else "Español")

        campos_obligatorios = [
            idioma_form,
            request.form.get("fecha_registro", "").strip(),
            request.form.get("numero_sap", "").strip(),
            request.form.get("area_estacion", "").strip(),
            request.form.get("titulo_idea", "").strip(),
            request.form.get("situacion_actual", "").strip(),
            request.form.get("idea_beneficio", "").strip(),
            request.form.get("nombre_completo", "").strip(),
        ]

        if (
            not all(campos_obligatorios)
            or not (1 <= len(deptos) <= 2)
            or not (1 <= len(desperdicios) <= 2)
        ):
            flash(
                "Please complete all required fields (select 1 or 2 options for department and reduction)."
                if es_en
                else "Por favor completa todos los campos obligatorios (selecciona 1 o 2 opciones en departamento y reducción).",
                "error",
            )
            return render_template("user_form.html", paso_formulario=True), 400

        fecha = request.form["fecha_registro"].strip()
        fy = calcular_fy(fecha)

        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO sugerencias (
                        idioma, fecha_registro, numero_sap, area_estacion,
                        departamento, reducir_eliminar, titulo_idea,
                        situacion_act, idea_beneficiio, nombre_completo,
                        aprobada, razon, implementada, responsable, departamento_admin,
                        anio_fiscal
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'Pendiente', '', '', '', '', %s)
                    """,
                    (
                        idioma_form,
                        fecha,
                        request.form["numero_sap"].strip(),
                        request.form["area_estacion"].strip(),
                        ", ".join(deptos),
                        ", ".join(desperdicios),
                        request.form["titulo_idea"].strip(),
                        request.form["situacion_actual"].strip(),
                        request.form["idea_beneficio"].strip(),
                        request.form["nombre_completo"].strip(),
                        fy,
                    ),
                )
            conn.commit()

        flash("¡Tu idea se guardó correctamente!", "success")
        return redirect(url_for("user_menu"))

    return render_template("user_form.html", paso_formulario=False)


@app.route("/salir")
def salir():
    session.clear()
    return redirect(url_for("index"))


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)