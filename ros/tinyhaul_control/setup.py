from glob import glob

from setuptools import setup

package_name = 'tinyhaul_control'

setup(
    name=package_name,
    version='0.1.0',
    packages=[package_name],
    data_files=[
        ('share/ament_index/resource_index/packages', ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml', 'README.md']),
        ('share/' + package_name + '/web', glob('web/*')),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='rc10-tinyhaul',
    maintainer_email='noreply@example.com',
    description='Control room: a browser page for orders, progress, people calls and the emergency stop.',
    license='Apache-2.0',
    tests_require=['pytest'],
    entry_points={
        'console_scripts': [
            'control = tinyhaul_control.gateway:main',
        ],
    },
)
