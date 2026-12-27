from django.db import migrations

def apply(apps, editor):
    for code,title in [('aq','Аквариус'),('tedo','ТеДо'),('sber','Сбер')]:
        apps.get_model('control','Organization').objects.get_or_create(code=code,defaults=dict(title=title,kind=code))
    Case=apps.get_model('control','Case')
    for c in Case.objects.all():
        c.registry_on=c.created.date()
        c.bank=c.decision
        for e in c.events.all().order_by('revision'):
            if e.action=='conclude':
                c.publication={**e.details,'text':e.text,'revision':e.revision}
                c.tedo='final'
            if e.action=='decide':
                c.formal={**e.details,'text':e.text,'revision':e.revision}
            if e.action=='appeal':
                apps.get_model('control','Appeal').objects.get_or_create(case=c,defaults={'event':e})
        c.save()
    if editor.connection.vendor=='postgresql':
        editor.execute("""CREATE FUNCTION fc_guard() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'Журнал неизменяем'; END $$""")
        for t in ['control_event','control_audit']:
            editor.execute(f'CREATE TRIGGER fc_guard BEFORE UPDATE OR DELETE ON {t} FOR EACH ROW EXECUTE FUNCTION fc_guard()')

def undo(apps,editor):
    if editor.connection.vendor=='postgresql':
        editor.execute("DROP FUNCTION fc_guard() CASCADE")

class Migration(migrations.Migration):
    dependencies=[('control','0001_initial')]
    operations=[migrations.RunPython(apply,undo)]
