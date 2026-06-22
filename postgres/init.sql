-- Create tenant table (just for the example)
CREATE TABLE tenants (
                       tenant_id UUID DEFAULT gen_random_uuid() PRIMARY KEY,
                       tenant_name VARCHAR(255) UNIQUE NOT NULL
);

-- Insert some sample data
INSERT INTO tenants (tenant_name)
VALUES
    ('microsoft'),
    ('amazon'),
    ('google');

CREATE TABLE nodes (
    id        BIGINT PRIMARY KEY,
    type      TEXT   NOT NULL,
    parent_id BIGINT REFERENCES nodes(id)
                  DEFERRABLE INITIALLY DEFERRED,
    position  INT    NOT NULL DEFAULT 0
);

CREATE INDEX idx_nodes_parent_id ON nodes(parent_id);

