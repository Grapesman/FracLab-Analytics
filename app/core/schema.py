"""SQLAlchemy Core relational model; no dependence on the UI."""
from sqlalchemy import (MetaData, Table, Column, BigInteger, Integer, Text, Date, DateTime, Float, Numeric,
                        Boolean, ForeignKey, ForeignKeyConstraint, UniqueConstraint, CheckConstraint, Index, Identity, func)
from sqlalchemy.dialects.postgresql import JSONB, DOUBLE_PRECISION

metadata=MetaData(naming_convention={'ix':'ix_%(table_name)s_%(column_0_name)s','uq':'uq_%(table_name)s_%(column_0_name)s','fk':'fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s','pk':'pk_%(table_name)s','ck':'ck_%(table_name)s_%(constraint_name)s'})
def pk(): return Column('id', BigInteger, Identity(), primary_key=True)
def fk(name,target,nullable=False): return Column(name,BigInteger,ForeignKey(target),nullable=nullable,index=True)
def ts(name='created_at'): return Column(name,DateTime(timezone=True),server_default=func.now(),nullable=False)
def text(name,nullable=False): return Column(name,Text,nullable=nullable)
def table(schema,name,*cols): return Table(name,metadata,pk(),*cols,schema=schema)

organization=table('core','organization',text('name'),text('display_name',True),UniqueConstraint('name'))
field=table('core','field',fk('organization_id','core.organization.id'),text('name'),text('display_name',True),UniqueConstraint('organization_id','name'))
well=table('core','well',fk('field_id','core.field.id'),text('number'),text('pad',True),text('description',True),text('operations_description',True),Column('description_rows',JSONB,nullable=False,server_default='[]'),text('display_name',True),UniqueConstraint('field_id','number'))
frac_operation=table('core','frac_operation',fk('well_id','core.well.id'),text('operation_key'),Column('operation_date',Date),text('description',True),text('display_name',True),UniqueConstraint('well_id','operation_key'),UniqueConstraint('id','well_id',name='uq_operation_id_well'))
document=table('raw','document',text('sha256'),Column('byte_size',BigInteger,nullable=False),text('format'),text('storage_key'),ts(),UniqueConstraint('sha256'),UniqueConstraint('storage_key'),CheckConstraint('byte_size >= 0',name='size'),CheckConstraint("sha256 ~ '^[0-9a-f]{64}$'",name='sha256'))
document_upload=table('raw','document_upload',fk('document_id','raw.document.id'),text('original_name'),fk('well_id','core.well.id',True),ts())
source_reference=table('raw','source_reference',fk('document_id','raw.document.id'),text('sheet'),text('cell'),text('original_value',True),text('formula',True),text('cached_value',True),text('value_type',True),UniqueConstraint('document_id','sheet','cell'))
import_job=table('staging','import_job',fk('upload_id','raw.document_upload.id'),text('parser_version',True),text('template',True),Column('status',Text,nullable=False,server_default='pending'),ts(),CheckConstraint("status IN ('pending','validated','rejected','published','failed')",name='status'))
candidate=table('staging','candidate',fk('job_id','staging.import_job.id'),fk('source_id','raw.source_reference.id',True),text('target'),Column('value',JSONB),Column('corrected_value',JSONB),text('status'))
issue=table('staging','issue',fk('job_id','staging.import_job.id'),fk('source_id','raw.source_reference.id',True),text('severity'),text('code'),text('message'),Column('resolved',Boolean,nullable=False,server_default='false'),CheckConstraint("severity IN ('warning','error')",name='severity'))
lab_report=table('core','lab_report',fk('well_id','core.well.id'),Column('operation_id',BigInteger,index=True),text('report_number'),Column('report_date',Date),fk('document_id','raw.document.id',True),Column('revision_no',Integer,nullable=False,server_default='1'),Column('formation_temp_c',DOUBLE_PRECISION),text('display_name',True),ForeignKeyConstraint(['operation_id','well_id'],['core.frac_operation.id','core.frac_operation.well_id'],name='fk_report_operation_same_well'),UniqueConstraint('well_id','report_number','report_date','revision_no',postgresql_nulls_not_distinct=True),CheckConstraint('revision_no > 0',name='revision'))
experiment=table('core','experiment',fk('report_id','core.lab_report.id'),text('experiment_key'),text('test_type',True),text('instrument',True),fk('document_id','raw.document.id',True),UniqueConstraint('report_id','experiment_key'))
measurement=table('core','measurement',fk('experiment_id','core.experiment.id'),Column('source_row',Integer,nullable=False),Column('ramp_no',Integer),Column('cycle_no',Integer),Column('ramp_step_no',Integer),Column('elapsed_min',DOUBLE_PRECISION),Column('sample_temp_c',DOUBLE_PRECISION),Column('pressure_psi',DOUBLE_PRECISION),Column('rotor_rpm',DOUBLE_PRECISION),Column('shear_rate_s_inv',DOUBLE_PRECISION),Column('shear_stress_pa',DOUBLE_PRECISION),Column('viscosity_mpas',DOUBLE_PRECISION),Column('bath_temp_c',DOUBLE_PRECISION),Column('fann_dial_raw',DOUBLE_PRECISION),Column('pv_raw',DOUBLE_PRECISION),Column('yp_raw',DOUBLE_PRECISION),UniqueConstraint('experiment_id','source_row'),CheckConstraint('source_row > 0',name='row'))
Index('ix_measurement_exp_time',measurement.c.experiment_id,measurement.c.elapsed_min)
rheology_fit=table('core','rheology_fit',fk('experiment_id','core.experiment.id'),Column('source_row',Integer,nullable=False),Column('elapsed_min',DOUBLE_PRECISION),Column('n_prime',DOUBLE_PRECISION),Column('k_prime_raw',DOUBLE_PRECISION),Column('r_squared',DOUBLE_PRECISION),fk('source_id','raw.source_reference.id',True),UniqueConstraint('experiment_id','source_row'))
water_sample=table('core','water_sample',fk('report_id','core.lab_report.id'),text('sample_key'),text('water_type',True),UniqueConstraint('report_id','sample_key'))
unit=table('core','unit',text('code'),text('label'),text('dimension',True),UniqueConstraint('code'))
lab_result=table('core','lab_result',fk('report_id','core.lab_report.id'),fk('water_sample_id','core.water_sample.id',True),text('parameter_code'),Column('value_numeric',Numeric),text('comparator',True),fk('unit_id','core.unit.id',True),text('raw_text',True),fk('source_id','raw.source_reference.id',True),CheckConstraint("comparator IS NULL OR comparator IN ('<','<=','=','>','>=')",name='comparator'))
reagent=table('core','reagent',text('name'),text('manufacturer',True),UniqueConstraint('name','manufacturer',postgresql_nulls_not_distinct=True))
recipe=table('core','recipe',fk('report_id','core.lab_report.id'),fk('experiment_id','core.experiment.id',True),text('recipe_key'),UniqueConstraint('report_id','recipe_key'))
recipe_component=table('core','recipe_component',fk('recipe_id','core.recipe.id'),fk('reagent_id','core.reagent.id'),text('role',True),text('lot',True),Column('concentration_min',Numeric),Column('concentration_max',Numeric),fk('unit_id','core.unit.id',True),fk('source_id','raw.source_reference.id',True),CheckConstraint('concentration_min IS NULL OR concentration_max IS NULL OR concentration_min <= concentration_max',name='range'))
journal_test=table('core','journal_test',fk('well_id','core.well.id',True),fk('document_id','raw.document.id'),text('sheet'),Column('source_row',Integer,nullable=False),text('test_number',True),Column('test_date',Date),text('test_type',True),text('contractor',True),Column('formation_temp_c',DOUBLE_PRECISION),Column('initial_viscosity_mpas',DOUBLE_PRECISION),Column('final_viscosity_mpas',DOUBLE_PRECISION),UniqueConstraint('document_id','sheet','source_row'),CheckConstraint('source_row > 0',name='row'))
event=table('audit','event',ts('occurred_at'),text('actor'),text('action'),text('entity'),Column('entity_id',BigInteger),Column('details',JSONB))
change=table('audit','change',fk('event_id','audit.event.id'),text('field_name'),Column('before_value',JSONB),Column('after_value',JSONB),text('reason'))
job_assignment=Table('job_assignment',metadata,Column('job_id',BigInteger,ForeignKey('staging.import_job.id'),primary_key=True),fk('report_id','core.lab_report.id',True),text('purpose'),Column('confirmed',Boolean,nullable=False,server_default='false'),ts('updated_at'),schema='staging')

stage_file=table('core','stage_file',
    fk('operation_id','core.frac_operation.id'),Column('stage',Integer,nullable=False),
    text('section'),fk('document_id','raw.document.id'),text('original_name'),ts(),
    CheckConstraint('stage >= 0',name='stage_nonnegative'),
    UniqueConstraint('operation_id','stage','section','document_id'))

frac_stage=table('core','frac_stage',fk('operation_id','core.frac_operation.id'),
    Column('number',Integer,nullable=False),ts(),UniqueConstraint('operation_id','number'),
    CheckConstraint('number >= 0 AND number <= 9999',name='stage_range'))
stage_file.append_constraint(ForeignKeyConstraint(['operation_id','stage'],['core.frac_stage.operation_id','core.frac_stage.number'],name='fk_file_operation_stage'))

water_registry_file=table('core','water_registry_file',
    fk('document_id','raw.document.id'),text('original_name'),
    Column('rows',JSONB,nullable=False),Column('analysis',JSONB,nullable=False,server_default='{}'),ts(),fk('well_id','core.well.id',True),UniqueConstraint('document_id','well_id',postgresql_nulls_not_distinct=True))

# Validated operational spreadsheet rows remain STAGING until a separate
# engineering review feature is implemented. No synthetic data enter CORE.
operation_dataset=table('staging','operation_dataset',
    fk('stage_file_id','core.stage_file.id'),text('template_version'),
    Column('synthetic',Boolean,nullable=False),Column('row_count',Integer,nullable=False),
    Column('payload',JSONB,nullable=False),ts(),UniqueConstraint('stage_file_id'),
    CheckConstraint('row_count > 0 AND row_count <= 10000',name='row_count'))

# Added by 0017. Native originals may be assigned to a particular leaf;
# an Excel dataset still belongs to the whole stage section.
stage_file.append_column(text('leaf',True))
operation_dataset.append_column(Column('summary',JSONB,nullable=False,server_default='{}'))
